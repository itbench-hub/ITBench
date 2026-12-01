FROM registry.access.redhat.com/ubi10/ubi-minimal:10.3-1796082554@sha256:efc1809513c1aa04dd47391d475daef594d386c9f7400a2d35ec0e8a3a25f257 AS certs

FROM registry.access.redhat.com/ubi10/go-toolset:1.27.4-1796058447@sha256:80fa11f02344ce2a0b46785cd8e78bdc92bf22311004874f36d5c5cd7b0fa0a4 AS builder

ENV CGO_ENABLED=0

WORKDIR /workspace/builder

COPY go.mod go.mod
COPY go.sum go.sum

RUN go mod download

COPY builder-config.yaml builder-config.yaml

RUN go tool builder --config builder-config.yaml

FROM gcr.io/distroless/static-debian13:nonroot@sha256:8ce6dd87e9823c5b48dcfb2c8604714ccb351ce59607327bcc4957448da279b5

COPY --chmod=555 --from=certs /etc/pki/ca-trust/extracted/pem/tls-ca-bundle.pem /etc/ssl/certs/ca-certificates.crt

WORKDIR /

COPY --chmod=755 --from=builder /workspace/opentelemetry-collector/itbench-otelcollector itbench-otelcollector

ENTRYPOINT ["/itbench-otelcollector"]

EXPOSE 4317 4318
