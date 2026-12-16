package recorder

import (
	"compress/gzip"
	"context"
	"database/sql"
	"encoding/csv"
	"fmt"
	"log/slog"
	"os"
	"path/filepath"
	"strings"
	"time"
	"unicode"

	"github.com/ClickHouse/clickhouse-go/v2"
)

const (
	batchSize  = 10_000
	timeFormat = "2006-01-02 15:04:05.000000000"
)

func openDB(addr, username, password, database string) *sql.DB {
	return clickhouse.OpenDB(&clickhouse.Options{
		Protocol: clickhouse.Native,
		Addr:     []string{addr},
		Auth: clickhouse.Auth{ // pragma: allowlist secret
			Database: database,
			Username: username,
			Password: password,
		},
		Compression: &clickhouse.Compression{
			Method: clickhouse.CompressionLZ4,
		},
		DialTimeout:     10 * time.Second,
		ReadTimeout:     120 * time.Second,
		MaxOpenConns:    2,
		MaxIdleConns:    2,
		ConnMaxLifetime: 10 * time.Minute,
	})
}

// Run exports the raw rows of every recorded table into outputDir, one gzip-compressed TSV per table.
//
// Time series (events, logs, spans) are limited to start <= time <= end. The Kubernetes topology tables hold object
// state, not just activity: the collector emits the initial state once at install time, and kubernetes.topology_graph
// is delta-encoded against it. They are therefore exported from the beginning, up to end, so objects that never
// changed during the window are still present.
func Run(ctx context.Context, addr, username, password, outputDir string, start, end time.Time) error {
	defaultDB := openDB(addr, username, password, "default")
	defer defaultDB.Close()

	jaegerDB := openDB(addr, username, password, "jaeger")
	defer jaegerDB.Close()

	if err := defaultDB.PingContext(ctx); err != nil {
		return fmt.Errorf("ping clickhouse: %w", err)
	}

	if err := os.MkdirAll(outputDir, 0o755); err != nil {
		return fmt.Errorf("mkdir %s: %w", outputDir, err)
	}

	startText := start.UTC().Format(timeFormat)
	endText := end.UTC().Format(timeFormat)

	upTo := fmt.Sprintf("Timestamp <= '%s'", endText)
	window := fmt.Sprintf("Timestamp >= '%s' AND Timestamp <= '%s'", startText, endText)
	spanWindow := fmt.Sprintf("start_time >= '%s' AND start_time <= '%s'", startText, endText)

	if err := exportQuery(ctx, defaultDB, outputDir, "k8s_events",
		fmt.Sprintf(`SELECT * FROM kubernetes.events WHERE %s ORDER BY Timestamp ASC`, window)); err != nil {
		slog.Error("k8s events", "err", err)
	}

	if err := exportQuery(ctx, defaultDB, outputDir, "k8s_topology_objects",
		fmt.Sprintf(`SELECT * FROM kubernetes.topology WHERE %s ORDER BY Timestamp ASC`, upTo)); err != nil {
		slog.Warn("k8s topology objects (table may not exist)", "err", err)
	}

	if err := exportQuery(ctx, defaultDB, outputDir, "k8s_topology_graph",
		fmt.Sprintf(`SELECT * FROM kubernetes.topology_graph WHERE %s ORDER BY Timestamp ASC, Seq ASC`, upTo)); err != nil {
		slog.Warn("k8s topology graph (table may not exist)", "err", err)
	}

	// Pods and nodes are emitted once as initial state, so like the topology they are not limited by start.
	if err := exportQuery(ctx, defaultDB, outputDir, "k8s_infrastructure",
		fmt.Sprintf(`SELECT * FROM kubernetes.infrastructure WHERE %s ORDER BY Timestamp ASC`, upTo)); err != nil {
		slog.Error("k8s infrastructure", "err", err)
	}

	if err := exportQuery(ctx, defaultDB, outputDir, "microservices_demo_logs",
		fmt.Sprintf(`SELECT * FROM microservices_demo.logs WHERE %s ORDER BY Timestamp ASC`, window)); err != nil {
		slog.Warn("microservices demo logs (table may not exist)", "err", err)
	}

	if err := exportQuery(ctx, defaultDB, outputDir, "otel_logs",
		fmt.Sprintf(`SELECT * FROM opentelemetry_demo.logs WHERE %s ORDER BY Timestamp ASC`, window)); err != nil {
		slog.Warn("otel logs (table may not exist)", "err", err)
	}

	if err := exportQuery(ctx, jaegerDB, outputDir, "jaeger_spans",
		fmt.Sprintf(`SELECT * FROM spans WHERE %s ORDER BY start_time ASC`, spanWindow)); err != nil {
		slog.Error("jaeger spans", "err", err)
	}

	return nil
}

// exportQuery streams a SQL query page-by-page directly into a gzip-compressed TSV file.
func exportQuery(ctx context.Context, db *sql.DB, baseDir, prefix, query string) error {
	path := filepath.Join(baseDir, prefix+".tsv.gz")
	base := stripLimitOffset(query)

	file, err := os.Create(path)
	if err != nil {
		return fmt.Errorf("create %s: %w", path, err)
	}
	defer file.Close()

	gz := gzip.NewWriter(file)
	defer gz.Close()

	writer := csv.NewWriter(gz)
	writer.Comma = '\t'
	writer.UseCRLF = false

	var (
		colNames []string
		total    int
	)

	for offset := 0; ; offset += batchSize {
		paged := fmt.Sprintf("%s LIMIT %d OFFSET %d", base, batchSize, offset)
		rows, err := db.QueryContext(ctx, paged)
		if err != nil {
			return fmt.Errorf("query: %w", err)
		}

		if colNames == nil {
			cols, err := rows.Columns()
			if err != nil {
				rows.Close()
				return fmt.Errorf("columns: %w", err)
			}
			colNames = cols
			if err := writer.Write(colNames); err != nil {
				rows.Close()
				return err
			}
		}

		vals := make([]any, len(colNames))
		ptrs := make([]any, len(colNames))
		for i := range vals {
			ptrs[i] = &vals[i]
		}
		row := make([]string, len(colNames))

		var batchCount int
		for rows.Next() {
			if err := rows.Scan(ptrs...); err != nil {
				rows.Close()
				return fmt.Errorf("scan: %w", err)
			}
			for i, v := range vals {
				row[i] = formatVal(v)
			}
			if err := writer.Write(row); err != nil {
				rows.Close()
				return err
			}
			total++
			batchCount++
		}
		if err := rows.Err(); err != nil {
			rows.Close()
			return err
		}
		rows.Close()

		if batchCount < batchSize {
			break
		}
	}

	writer.Flush()
	if err := writer.Error(); err != nil {
		return err
	}
	if err := gz.Close(); err != nil {
		return fmt.Errorf("close gzip %s: %w", path, err)
	}

	if total == 0 {
		_ = os.Remove(path)
		slog.Debug("no rows", "prefix", prefix)
	} else {
		slog.Info("wrote", "file", path, "rows", total)
	}

	return nil
}

func formatVal(v any) string {
	if v == nil {
		return ""
	}
	switch val := v.(type) {
	case string:
		return val
	case []byte:
		return string(val)
	default:
		return fmt.Sprintf("%v", val)
	}
}

// stripLimitOffset removes a trailing LIMIT [n] OFFSET [n] or LIMIT [n] clause.
// Only strips clauses where the argument is a plain integer, so subquery limits are safe.
func stripLimitOffset(q string) string {
	upper := strings.ToUpper(strings.TrimRight(q, " \t\n\r"))
	for _, kw := range []string{"OFFSET", "LIMIT"} {
		if idx := strings.LastIndex(upper, kw); idx >= 0 {
			rest := strings.TrimSpace(upper[idx+len(kw):])
			if rest != "" && strings.IndexFunc(rest, func(r rune) bool { return !unicode.IsDigit(r) }) == -1 {
				q = strings.TrimRight(q[:idx], " \t\n\r")
				upper = upper[:idx]
			}
		}
	}
	return strings.TrimRight(q, " \t\n\r")
}
