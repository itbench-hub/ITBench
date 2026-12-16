package main

import (
	"context"
	"log/slog"
	"os"
	"time"

	"github.com/itbench-hub/ITBench/components/recorders/clickhouse/internal/recorder"
)

func main() {
	host := os.Getenv("CLICKHOUSE_HOST")
	username := os.Getenv("CLICKHOUSE_USER")
	password := os.Getenv("CLICKHOUSE_PASSWORD")

	if host == "" {
		slog.Error("CLICKHOUSE_HOST environment variable is not set")
		os.Exit(1)
	}
	if username == "" {
		slog.Error("CLICKHOUSE_USER environment variable is not set")
		os.Exit(1)
	}
	if password == "" {
		slog.Error("CLICKHOUSE_PASSWORD environment variable is not set")
		os.Exit(1)
	}

	outputDir := os.Getenv("OUTPUT_DIR")
	if outputDir == "" {
		outputDir = "/records"
	}

	startRaw := os.Getenv("RECORDING_START_TIMESTAMP")
	if startRaw == "" {
		slog.Error("RECORDING_START_TIMESTAMP environment variable is not set")
		os.Exit(1)
	}

	start, err := time.Parse(time.RFC3339, startRaw)
	if err != nil {
		slog.Error("could not parse RECORDING_START_TIMESTAMP", "raw", startRaw, "err", err)
		os.Exit(1)
	}

	endRaw := os.Getenv("RECORDING_END_TIMESTAMP")
	if endRaw == "" {
		slog.Error("RECORDING_END_TIMESTAMP environment variable is not set")
		os.Exit(1)
	}

	end, err := time.Parse(time.RFC3339, endRaw)
	if err != nil {
		slog.Error("could not parse RECORDING_END_TIMESTAMP", "raw", endRaw, "err", err)
		os.Exit(1)
	}

	slog.Info("starting clickhouse recorder", "output_dir", outputDir, "start", start.UTC(), "end", end.UTC())

	if err := recorder.Run(context.Background(), host, username, password, outputDir, start, end); err != nil {
		slog.Error("recorder failed", "err", err)
		os.Exit(1)
	}
	slog.Info("clickhouse recording completed successfully")
}
