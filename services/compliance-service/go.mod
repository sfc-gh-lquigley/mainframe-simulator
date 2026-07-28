module github.com/sfc-gh-lquigley/mainframe-simulator/compliance-service

go 1.21

require (
	go.opentelemetry.io/otel v1.21.0
	go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp v1.21.0
	go.opentelemetry.io/otel/sdk v1.21.0
	go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp v0.46.1
	go.uber.org/zap v1.26.0
)
