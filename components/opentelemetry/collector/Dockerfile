FROM registry.access.redhat.com/ubi10/ubi-minimal:10.3-1796161733@sha256:aebb7daff686a9f738ef94f0727a933de3280ecece334b0c235bbeffe8824332 AS certs

FROM registry.access.redhat.com/ubi10/go-toolset:1.27.4-1796214065@sha256:8ebb0f0fd256f9185fcdfd896210cbf79f7656c1bd30a4159ec7d8d66c6c1b6b AS builder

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
