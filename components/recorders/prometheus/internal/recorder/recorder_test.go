package recorder_test

import (
	"compress/gzip"
	"context"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"io"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"testing"
	"time"

	"github.com/testcontainers/testcontainers-go"
	"github.com/testcontainers/testcontainers-go/wait"

	"github.com/itbench-hub/ITBench/components/recorders/prometheus/internal/recorder"
)

const image = "quay.io/prometheus/prometheus:v3.17.0@sha256:6f3b8b7ead4fb2d146b89503b5d244ee51dfa58316badee0fabbbca78c141438"

// prometheusConfig is a minimal Prometheus configuration that defines one
// alerting rule which fires immediately (expr: 1 == 1), and scrapes itself with
// pod and namespace labels so that the metrics export has a pod series to find.
const prometheusConfig = `
global:
  scrape_interval: 1s
  evaluation_interval: 1s

rule_files:
  - /etc/prometheus/rules.yml

scrape_configs:
  - job_name: self
    static_configs:
      - targets: ["127.0.0.1:9090"]
        labels:
          namespace: test-ns
          pod: test-pod
`

const prometheusRules = `
groups:
  - name: integration
    rules:
      - alert: AlwaysFiring
        expr: vector(1)
        labels:
          severity: critical
        annotations:
          summary: "Integration test alert"
`

func TestRun(t *testing.T) {
	ctx := context.Background()

	// Write config and rules to temp files so testcontainers can mount them.
	cfgFile := writeTempFile(t, "prometheus.yml", prometheusConfig)
	rulesFile := writeTempFile(t, "rules.yml", prometheusRules)

	ctr, err := testcontainers.GenericContainer(ctx, testcontainers.GenericContainerRequest{
		ContainerRequest: testcontainers.ContainerRequest{
			Image:        image,
			ExposedPorts: []string{"9090/tcp"},
			Files: []testcontainers.ContainerFile{
				{HostFilePath: cfgFile, ContainerFilePath: "/etc/prometheus/prometheus.yml", FileMode: 0o444},
				{HostFilePath: rulesFile, ContainerFilePath: "/etc/prometheus/rules.yml", FileMode: 0o444},
			},
			Cmd: []string{
				"--config.file=/etc/prometheus/prometheus.yml",
				"--storage.tsdb.path=/prometheus",
			},
			WaitingFor: wait.ForHTTP("/-/ready").WithPort("9090/tcp").WithStartupTimeout(60 * time.Second),
		},
		Started: true,
	})
	if err != nil {
		t.Fatalf("start prometheus container: %v", err)
	}
	t.Cleanup(func() { _ = ctr.Terminate(ctx) })

	endpoint, err := ctr.PortEndpoint(ctx, "9090/tcp", "http")
	if err != nil {
		t.Fatalf("get endpoint: %v", err)
	}

	// Wait for AlwaysFiring alert and self-scrape metrics to be recorded in TSDB.
	if err := waitForMetric(ctx, endpoint, `ALERTS{alertname="AlwaysFiring",alertstate="firing"}`, 30*time.Second); err != nil {
		t.Fatalf("alert not in TSDB: %v", err)
	}
	if err := waitForMetric(ctx, endpoint, `up{namespace="test-ns",pod="test-pod"} == 1`, 30*time.Second); err != nil {
		t.Fatalf("target not scraped: %v", err)
	}

	outDir := t.TempDir()
	start := time.Now().UTC()
	time.Sleep(5 * time.Second)
	end := time.Now().UTC()

	namespaces := []string{"test-ns"}
	if err := recorder.Run(ctx, endpoint, "", outDir, namespaces, start, end); err != nil {
		t.Fatalf("recorder.Run: %v", err)
	}

	// One export covers the whole window, with no snapshot directories and no filtered copies.
	assertFileNotEmpty(t, filepath.Join(outDir, "metrics_pod", "pod_test-pod.tsv.gz"))
	for _, rel := range []string{"snapshots", filepath.Join("metrics_pod", "pod_test-pod_filtered.tsv.gz")} {
		if _, err := os.Stat(filepath.Join(outDir, rel)); err == nil {
			t.Errorf("unexpected %s", rel)
		}
	}

	// The alert is exported as samples, so its rows can show the evaluation times and any gaps.
	rows := readTSV(t, filepath.Join(outDir, "alerts.tsv.gz"))
	if len(rows) < 2 {
		t.Fatalf("expected several alert samples over 5s at a 1s evaluation interval, got %d", len(rows))
	}
	var previous time.Time
	for _, row := range rows {
		if row["alert_name"] != "AlwaysFiring" {
			t.Errorf("unexpected alert %q", row["alert_name"])
		}
		if row["alert_state"] != "firing" {
			t.Errorf("expected state firing, got %q", row["alert_state"])
		}
		var tags map[string]string
		if err := json.Unmarshal([]byte(row["tags"]), &tags); err != nil {
			t.Fatalf("tags %q are not JSON: %v", row["tags"], err)
		}
		if tags["severity"] != "critical" {
			t.Errorf("expected the severity label in tags, got %v", tags)
		}
		sampleTime, err := time.Parse("2006-01-02 15:04:05.000", row["timestamp"])
		if err != nil {
			t.Fatalf("parse sample time %q: %v", row["timestamp"], err)
		}
		if !previous.IsZero() && !sampleTime.After(previous) {
			t.Errorf("alert samples are not in time order: %s after %s", sampleTime, previous)
		}
		previous = sampleTime
	}

	// A window that ends before it starts is an error, not an empty export.
	if err := recorder.Run(ctx, endpoint, "", t.TempDir(), namespaces, end, start); err == nil {
		t.Errorf("expected an error when the end is before the start")
	}
}

// readTSV reads a gzip-compressed TSV file into one map per row, keyed by the header.
func readTSV(t *testing.T, path string) []map[string]string {
	t.Helper()
	f, err := os.Open(path)
	if err != nil {
		t.Fatalf("open %s: %v", path, err)
	}
	defer f.Close()

	gz, err := gzip.NewReader(f)
	if err != nil {
		t.Fatalf("gunzip %s: %v", path, err)
	}
	defer gz.Close()

	r := csv.NewReader(gz)
	r.Comma = '\t'
	records, err := r.ReadAll()
	if err != nil {
		t.Fatalf("parse %s: %v", path, err)
	}
	if len(records) == 0 {
		t.Fatalf("%s has no header", path)
	}

	rows := make([]map[string]string, 0, len(records)-1)
	for _, record := range records[1:] {
		row := make(map[string]string, len(record))
		for i, header := range records[0] {
			row[header] = record[i]
		}
		rows = append(rows, row)
	}
	return rows
}

// waitForMetric polls Prometheus /api/v1/query until the query returns at least one result
// or the timeout expires.
func waitForMetric(ctx context.Context, endpoint, query string, timeout time.Duration) error {
	client := &http.Client{Timeout: 5 * time.Second}
	deadline := time.Now().Add(timeout)
	for time.Now().Before(deadline) {
		req, _ := http.NewRequestWithContext(ctx, http.MethodGet, endpoint+"/api/v1/query?query="+url.QueryEscape(query), nil)
		resp, err := client.Do(req)
		if err == nil {
			body, _ := io.ReadAll(resp.Body)
			resp.Body.Close()
			var qr struct {
				Status string `json:"status"`
				Data   struct {
					Result []any `json:"result"`
				} `json:"data"`
			}
			if json.Unmarshal(body, &qr) == nil && qr.Status == "success" && len(qr.Data.Result) > 0 {
				return nil
			}
		}
		time.Sleep(250 * time.Millisecond)
	}
	return fmt.Errorf("query %q did not return results within %s", query, timeout)
}

func assertFileNotEmpty(t *testing.T, path string) {
	t.Helper()
	info, err := os.Stat(path)
	if err != nil {
		t.Errorf("expected file %s: %v", path, err)
		return
	}
	if info.Size() == 0 {
		t.Errorf("file %s is empty", path)
	}
}

func writeTempFile(t *testing.T, name, content string) string {
	t.Helper()
	dir := t.TempDir()
	path := filepath.Join(dir, name)
	if err := os.WriteFile(path, []byte(content), 0o644); err != nil {
		t.Fatalf("write temp file %s: %v", name, err)
	}
	return path
}
