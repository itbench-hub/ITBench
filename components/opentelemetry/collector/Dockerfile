FROM ghcr.io/open-telemetry/opentelemetry-collector-releases/opentelemetry-collector-builder:0.167.0@sha256:b855ae259ace5da37c01727cc9644392c8250df2861d8d4376250ce2f3fc54c6 AS builder

WORKDIR /workspace/builder

COPY builder-config.yaml builder-config.yaml

RUN ocb --config builder-config.yaml

FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5

WORKDIR /

COPY --chmod=755 --from=builder /workspace/opentelemetry-collector/itbench-otelcollector itbench-otelcollector

ENTRYPOINT ["/itbench-otelcollector"]

EXPOSE 4317 4318
