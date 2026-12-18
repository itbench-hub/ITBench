package recorder_test

import (
	"compress/gzip"
	"context"
	"database/sql"
	"encoding/csv"
	"os"
	"path/filepath"
	"testing"
	"time"

	ch "github.com/ClickHouse/clickhouse-go/v2"
	"github.com/testcontainers/testcontainers-go/modules/clickhouse"

	"github.com/itbench-hub/ITBench/components/recorders/clickhouse/internal/recorder"
)

const (
	image        = "docker.io/clickhouse/clickhouse-server:26.11.24@sha256:ed6637bcf984284c9f19dd9ca90e4414934eac7fa7ff0549f324603bcb2d1e19"
	testPassword = "testpassword" // pragma: allowlist secret
)

func TestRun(t *testing.T) {
	ctx := context.Background()

	ctr, err := clickhouse.Run(ctx, image,
		clickhouse.WithPassword(testPassword),
	)
	if err != nil {
		t.Fatalf("start clickhouse container: %v", err)
	}
	t.Cleanup(func() { _ = ctr.Terminate(ctx) })

	// ConnectionHost returns "host:mappedPort" for the native TCP port (9000).
	addr, err := ctr.ConnectionHost(ctx)
	if err != nil {
		t.Fatalf("get connection host: %v", err)
	}

	if err := seed(ctx, addr, testPassword); err != nil {
		t.Fatalf("seed: %v", err)
	}

	outDir := t.TempDir()
	namespaces := []string{"otel-demo"}
	if err := recorder.Run(ctx, addr, "default", testPassword, outDir, namespaces); err != nil {
		t.Fatalf("recorder.Run: %v", err)
	}

	// ── complete files must exist ─────────────────────────────────────────
	for _, f := range []string{
		"k8s_events.tsv.gz",
		"k8s_topology_objects.tsv.gz",
		"k8s_infrastructure.tsv.gz",
		"otel_logs.tsv.gz",
		"jaeger_spans.tsv.gz",
	} {
		assertFile(t, outDir, f)
	}

	// ── filtered files must exist ─────────────────────────────────────────
	for _, f := range []string{
		"k8s_events_filtered.tsv.gz",
		"k8s_infrastructure_filtered.tsv.gz",
		"otel_logs_filtered.tsv.gz",
		"jaeger_spans_filtered.tsv.gz",
	} {
		assertFile(t, outDir, f)
	}

	// ── filtered logs must only contain WARN/ERROR/FATAL rows ─────────────
	assertLiteLogsFiltered(t, outDir)

	// ── test snapshot milestone mode ─────────────────────────────────────
	snapshotDir := t.TempDir()
	t1 := time.Date(2024, 1, 1, 0, 0, 0, 500000000, time.UTC)
	if err := recorder.Run(ctx, addr, "default", testPassword, snapshotDir, namespaces, t1); err != nil {
		t.Fatalf("recorder.Run with snapshot timestamp: %v", err)
	}

	snapSubDir := filepath.Join(snapshotDir, "snapshots", "2024-01-01T00-00-00.500000")
	for _, f := range []string{
		"k8s_events.tsv.gz",
		"k8s_events_filtered.tsv.gz",
		"k8s_topology_objects.tsv.gz",
	} {
		assertFile(t, snapSubDir, f)
	}
}

// seedDB opens a *sql.DB for DDL/DML seeding — same TCP options as the recorder.
// addr is host:port.
func seedDB(addr, password string) *sql.DB {
	return ch.OpenDB(&ch.Options{
		Protocol: ch.Native,
		Addr:     []string{addr},
		Auth: ch.Auth{ // pragma: allowlist secret
			Database: "default",
			Username: "default",
			Password: password,
		},
		DialTimeout: 10 * time.Second,
		ReadTimeout: 30 * time.Second,
	})
}

// seed creates the required tables and inserts representative rows.
// addr is host:port.
func seed(ctx context.Context, addr, password string) error {
	db := seedDB(addr, password)
	defer db.Close()

	ddl := []string{
		`CREATE DATABASE IF NOT EXISTS jaeger`,
		`CREATE DATABASE IF NOT EXISTS kubernetes`,
		`CREATE DATABASE IF NOT EXISTS otel_demo`,

		`CREATE TABLE IF NOT EXISTS kubernetes.events (
			Timestamp DateTime64(9),
			Body String,
			ResourceAttributes Map(String, String),
			LogAttributes Map(String, String)
		) ENGINE = MergeTree() ORDER BY Timestamp`,

		`CREATE TABLE IF NOT EXISTS kubernetes.infrastructure (
			Timestamp DateTime64(9),
			Body String,
			ResourceAttributes Map(String, String),
			LogAttributes Map(String, String)
		) ENGINE = MergeTree() ORDER BY Timestamp`,

		`CREATE TABLE IF NOT EXISTS kubernetes.topology (
			Timestamp DateTime64(9),
			Body String,
			ResourceAttributes Map(String, String),
			LogAttributes Map(String, String)
		) ENGINE = MergeTree() ORDER BY Timestamp`,

		`CREATE DATABASE IF NOT EXISTS opentelemetry_demo`,

		`CREATE TABLE IF NOT EXISTS opentelemetry_demo.logs (
			Timestamp DateTime64(9),
			TraceId String,
			SpanId String,
			TraceFlags UInt8,
			SeverityText String,
			SeverityNumber UInt8,
			ServiceName String,
			Body String,
			ResourceAttributes Map(String, String),
			LogAttributes Map(String, String)
		) ENGINE = MergeTree() ORDER BY Timestamp`,

		`CREATE TABLE IF NOT EXISTS jaeger.spans (
			id String,
			trace_id String,
			trace_state String,
			parent_span_id String,
			name String,
			kind String,
			start_time DateTime64(9),
			status_code String,
			status_message String,
			duration Int64,
			service_name String,
			scope_name String,
			scope_version String
		) ENGINE = MergeTree() ORDER BY start_time`,
	}

	for _, stmt := range ddl {
		if _, err := db.ExecContext(ctx, stmt); err != nil {
			return err
		}
	}

	dml := []string{
		`INSERT INTO kubernetes.events VALUES
			('2024-01-01 00:00:00', '{"type":"Normal"}', {'k8s.namespace.name': 'otel-demo'}, {})`,

		`INSERT INTO kubernetes.infrastructure VALUES
			('2024-01-01 00:00:00', '{"kind":"Pod"}', {'k8s.namespace.name': 'otel-demo'}, {'k8s.resource.name': 'Pod'})`,

		`INSERT INTO kubernetes.topology VALUES
			('2024-01-01 00:00:00', '{"object":{"kind":"Pod"},"type":"ADDED"}', {'k8s.namespace.name': 'otel-demo'}, {'k8s.resource.name': 'pods'})`,

		// INFO row — must NOT appear in lite export
		`INSERT INTO opentelemetry_demo.logs VALUES
			('2024-01-01 00:00:00', '', '', 0, 'INFO', 9, 'svc-a', 'info message', {}, {})`,
		// ERROR row — must appear in lite export
		`INSERT INTO opentelemetry_demo.logs VALUES
			('2024-01-01 00:00:01', '', '', 0, 'ERROR', 17, 'svc-a', 'error message', {}, {})`,

		// OK trace — must NOT appear in lite export
		`INSERT INTO jaeger.spans VALUES
			('sid1', 'tid1', '', '', 'op', 'SERVER', '2024-01-01 00:00:00', 'STATUS_CODE_OK', '', 1000000, 'svc-a', '', '')`,
		// Error trace — must appear in lite export
		`INSERT INTO jaeger.spans VALUES
			('sid2', 'tid2', '', '', 'op', 'SERVER', '2024-01-01 00:00:01', 'STATUS_CODE_ERROR', 'failed', 2000000, 'svc-a', '', '')`,
	}

	for _, stmt := range dml {
		if _, err := db.ExecContext(ctx, stmt); err != nil {
			return err
		}
	}
	return nil
}

func assertFile(t *testing.T, outDir, rel string) {
	t.Helper()
	path := filepath.Join(outDir, rel)
	info, err := os.Stat(path)
	if err != nil {
		t.Errorf("expected file %s: %v", rel, err)
		return
	}
	if info.Size() == 0 {
		t.Errorf("file %s is empty", rel)
	}
}

// assertLiteLogsFiltered checks that otel_logs_filtered.tsv.gz contains only
// WARN/ERROR/FATAL rows and not INFO.
func assertLiteLogsFiltered(t *testing.T, outDir string) {
	t.Helper()
	path := filepath.Join(outDir, "otel_logs_filtered.tsv.gz")
	f, err := os.Open(path)
	if err != nil {
		t.Fatalf("open lite logs: %v", err)
	}
	defer f.Close()

	gz, err := gzip.NewReader(f)
	if err != nil {
		t.Fatalf("gunzip lite logs: %v", err)
	}
	defer gz.Close()

	r := csv.NewReader(gz)
	r.Comma = '\t'
	records, err := r.ReadAll()
	if err != nil {
		t.Fatalf("parse lite logs tsv: %v", err)
	}

	// Find severity_text column index from header.
	if len(records) < 2 {
		t.Fatalf("lite logs tsv has fewer than 2 rows (header + data)")
	}
	sevCol := -1
	for i, h := range records[0] {
		if h == "severity_text" {
			sevCol = i
			break
		}
	}
	if sevCol < 0 {
		t.Fatalf("severity_text column not found in lite logs header")
	}

	for _, row := range records[1:] {
		sev := row[sevCol]
		if sev == "INFO" || sev == "DEBUG" || sev == "TRACE" {
			t.Errorf("lite logs contains unexpected severity %q", sev)
		}
	}
}
