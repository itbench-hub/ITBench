package recorder

import (
	"compress/gzip"
	"context"
	"crypto/tls"
	"encoding/csv"
	"encoding/json"
	"fmt"
	"log/slog"
	"net/http"
	"os"
	"path/filepath"
	"strings"
	"time"

	prometheusapi "github.com/prometheus/client_golang/api"
	prometheusv1 "github.com/prometheus/client_golang/api/prometheus/v1"
	"github.com/prometheus/common/model"
)

// Run exports every raw sample in the window (start, end] from Prometheus into outputDir, as gzip-compressed TSV:
//
//   - alerts.tsv.gz: the ALERTS series, pending and firing. A sample exists for each rule evaluation while an alert is
//     active, so gaps between runs of samples show an alert that cleared and fired again.
//   - metrics_pod/pod_<pod>.tsv.gz: every series of the given namespaces that has a pod label.
//   - metrics_service/service_<service>.tsv.gz: the span metrics and Istio request metrics of the given namespaces.
//
// endpoint is the full HTTP URL of the Prometheus server (e.g. "http://prometheus:9090").
// token is an optional Bearer token; pass empty string if not needed.
func Run(ctx context.Context, endpoint, token, outputDir string, namespaces []string, start, end time.Time) error {
	window := end.Sub(start)
	if window <= 0 {
		return fmt.Errorf("recording end %s is not after start %s", end.Format(time.RFC3339), start.Format(time.RFC3339))
	}

	client, err := prometheusapi.NewClient(prometheusapi.Config{
		Address:      endpoint,
		RoundTripper: newRoundTripper(token),
	})
	if err != nil {
		return fmt.Errorf("create prometheus client: %w", err)
	}

	api := prometheusv1.NewAPI(client)

	if err := os.MkdirAll(outputDir, 0o755); err != nil {
		return fmt.Errorf("mkdir %s: %w", outputDir, err)
	}

	if err := exportAlerts(ctx, api, outputDir, window, end); err != nil {
		return err
	}
	return exportMetrics(ctx, api, outputDir, namespaces, window, end)
}

// exportAlerts writes every sample of the ALERTS series in the window. The files are written lazily,
// so a window without active alerts creates no file.
func exportAlerts(ctx context.Context, api prometheusv1.API, baseDir string, window time.Duration, end time.Time) error {
	matrix, err := queryMatrix(ctx, api, "ALERTS", window, end)
	if err != nil {
		return err
	}

	alerts := tsvSet{}
	defer alerts.close()

	path := filepath.Join(baseDir, "alerts.tsv.gz")
	for _, series := range matrix {
		_, tags := splitMetric(series.Metric)
		tagsJSON, err := json.Marshal(tags)
		if err != nil {
			return fmt.Errorf("encode alert labels: %w", err)
		}
		for _, sample := range series.Values {
			if err := alerts.write(
				path,
				[]string{"alert_name", "alert_state", "timestamp", "value", "tags"},
				[]string{
					tags["alertname"],
					tags["alertstate"],
					sample.Timestamp.Time().UTC().Format(sampleTimeFormat),
					sample.Value.String(),
					string(tagsJSON),
				},
			); err != nil {
				return err
			}
		}
	}

	slog.Info("wrote alerts", "file", path, "series", len(matrix))
	return nil
}

const sampleTimeFormat = "2006-01-02 15:04:05.000"

// serviceQuery selects one family of service series for a namespace.
type serviceQuery struct {
	selector     string // format string with one %q verb for the namespace
	namespaceKey string
	serviceKey   string
}

var serviceQueries = []serviceQuery{
	{
		selector:     `traces_span_metrics_duration_milliseconds_bucket{namespace=%q,service_name!~"flagd|load-generator"}`,
		namespaceKey: "namespace",
		serviceKey:   "service_name",
	},
	{
		selector:     `traces_span_metrics_calls_total{namespace=%q,service_name!~"flagd|load-generator",status_code="STATUS_CODE_ERROR"}`,
		namespaceKey: "namespace",
		serviceKey:   "service_name",
	},
	{
		selector:     `istio_request_duration_milliseconds_bucket{destination_workload_namespace=%q,destination_canonical_service!="load-generator"}`,
		namespaceKey: "destination_workload_namespace",
		serviceKey:   "destination_canonical_service",
	},
	{
		selector:     `istio_requests_total{destination_workload_namespace=%q,destination_canonical_service!="load-generator",response_code!~"2.*"}`,
		namespaceKey: "destination_workload_namespace",
		serviceKey:   "destination_canonical_service",
	},
}

// exportMetrics writes the pod and service metrics of the given namespaces for the window
// (end-window, end] into baseDir. The files are written lazily, so series without samples create no file.
func exportMetrics(ctx context.Context, api prometheusv1.API, baseDir string, namespaces []string, window time.Duration, ts time.Time) error {
	for _, d := range []string{
		filepath.Join(baseDir, "metrics_pod"),
		filepath.Join(baseDir, "metrics_service"),
	} {
		if err := os.MkdirAll(d, 0o755); err != nil {
			return fmt.Errorf("mkdir %s: %w", d, err)
		}
	}

	pods, services := tsvSet{}, tsvSet{}
	defer func() {
		pods.close()
		services.close()
	}()

	safeReplacer := strings.NewReplacer("/", "_", " ", "_")

	for _, ns := range namespaces {
		matrix, err := queryMatrix(ctx, api, fmt.Sprintf(`{namespace=%q,pod!=""}`, ns), window, ts)
		if err != nil {
			slog.Error("pod metrics export", "namespace", ns, "err", err)
		}
		for _, series := range matrix {
			name, tags := splitMetric(series.Metric)
			pod := tags["pod"]
			safePod := safeReplacer.Replace(pod)
			tagsJSON, err := json.Marshal(tags)
			if err != nil {
				return fmt.Errorf("encode labels of %s: %w", name, err)
			}

			for _, sample := range series.Values {
				if err := pods.write(
					filepath.Join(baseDir, "metrics_pod", fmt.Sprintf("pod_%s.tsv.gz", safePod)),
					[]string{"metric_name", "timestamp", "value", "pod_name", "namespace", "tags"},
					[]string{
						name,
						sample.Timestamp.Time().UTC().Format(sampleTimeFormat),
						sample.Value.String(),
						pod,
						tags["namespace"],
						string(tagsJSON),
					},
				); err != nil {
					return err
				}
			}
		}

		for _, query := range serviceQueries {
			matrix, err := queryMatrix(ctx, api, fmt.Sprintf(query.selector, ns), window, ts)
			if err != nil {
				slog.Warn("service metrics export", "namespace", ns, "selector", query.selector, "err", err)
				continue
			}
			for _, series := range matrix {
				name, tags := splitMetric(series.Metric)
				service := tags[query.serviceKey]
				tagsJSON, err := json.Marshal(tags)
				if err != nil {
					return fmt.Errorf("encode labels of %s: %w", name, err)
				}

				for _, sample := range series.Values {
					if err := services.write(
						filepath.Join(baseDir, "metrics_service", fmt.Sprintf("service_%s.tsv.gz", service)),
						[]string{"metric_name", "timestamp", "value", "service_name", "namespace", "tags"},
						[]string{
							name,
							sample.Timestamp.Time().UTC().Format(sampleTimeFormat),
							sample.Value.String(),
							service,
							tags[query.namespaceKey],
							string(tagsJSON),
						},
					); err != nil {
						return err
					}
				}
			}
		}
	}

	return nil
}

// queryMatrix evaluates selector[window] at ts, which returns every raw sample in the window.
func queryMatrix(ctx context.Context, api prometheusv1.API, selector string, window time.Duration, ts time.Time) (model.Matrix, error) {
	query := fmt.Sprintf("%s[%s]", selector, model.Duration(window))
	val, warnings, infos, err := api.Query(ctx, query, ts)
	if err != nil {
		return nil, fmt.Errorf("query %s at %s: %w", query, ts.Format(time.RFC3339), err)
	}
	if len(warnings) > 0 {
		slog.Warn("query warnings", "query", query, "warnings", warnings)
	}
	if len(infos) > 0 {
		slog.Info("query infos", "query", query, "infos", infos)
	}
	matrix, ok := val.(model.Matrix)
	if !ok {
		return nil, fmt.Errorf("query %s returned %s, expected a matrix", query, val.Type())
	}
	return matrix, nil
}

// splitMetric returns the metric name and the remaining labels of a series.
func splitMetric(metric model.Metric) (string, map[string]string) {
	tags := make(map[string]string, len(metric))
	for k, v := range metric {
		if k == model.MetricNameLabel {
			continue
		}
		tags[string(k)] = string(v)
	}
	return string(metric[model.MetricNameLabel]), tags
}

// tsvSet holds gzip-compressed TSV files by path. A file is created, with its header, on the first write.
type tsvSet map[string]*lazyTSV

func (s tsvSet) write(path string, headers, row []string) error {
	l, ok := s[path]
	if !ok {
		l = &lazyTSV{path: path, headers: headers}
		s[path] = l
	}
	return l.write(row)
}

func (s tsvSet) close() {
	for _, l := range s {
		l.close()
	}
}

// lazyTSV opens and writes a header to a gzip-compressed TSV file on the first write call.
type lazyTSV struct {
	path    string
	headers []string
	f       *os.File
	gz      *gzip.Writer
	w       *csv.Writer
}

func (l *lazyTSV) write(row []string) error {
	if l.f == nil {
		f, err := os.Create(l.path)
		if err != nil {
			return fmt.Errorf("create %s: %w", l.path, err)
		}
		gz := gzip.NewWriter(f)
		w := csv.NewWriter(gz)
		w.Comma = '\t'
		w.UseCRLF = false
		if err := w.Write(l.headers); err != nil {
			gz.Close()
			f.Close()
			return err
		}
		l.f = f
		l.gz = gz
		l.w = w
	}
	return l.w.Write(row)
}

func (l *lazyTSV) close() {
	if l.f == nil {
		return
	}
	l.w.Flush()
	if err := l.w.Error(); err != nil {
		slog.Error("flush tsv", "path", l.path, "err", err)
	}
	if err := l.gz.Close(); err != nil {
		slog.Error("close gzip", "path", l.path, "err", err)
	}
	l.f.Close()
}

// roundTripper wraps http.DefaultTransport and injects a Bearer token when set.
type roundTripper struct {
	token string
	inner http.RoundTripper
}

func newRoundTripper(token string) http.RoundTripper {
	tr := http.DefaultTransport.(*http.Transport).Clone()
	tr.TLSClientConfig = &tls.Config{InsecureSkipVerify: true}
	if token == "" {
		return tr
	}
	return &roundTripper{token: token, inner: tr}
}

func (rt *roundTripper) RoundTrip(req *http.Request) (*http.Response, error) {
	req = req.Clone(req.Context())
	req.Header.Set("Authorization", "Bearer "+rt.token)
	return rt.inner.RoundTrip(req)
}
