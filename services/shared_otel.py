"""
Shared OTel configuration for Python FastAPI services
"""
import os
import logging
from opentelemetry import trace, metrics
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor
from opentelemetry.sdk.metrics import MeterProvider
from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
from opentelemetry.sdk.resources import Resource
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter
from opentelemetry.exporter.otlp.proto.http._log_exporter import OTLPLogExporter
from opentelemetry.sdk._logs import LoggerProvider, LoggingHandler
from opentelemetry.sdk._logs.export import BatchLogRecordProcessor
from opentelemetry.instrumentation.logging import LoggingInstrumentor


def setup_otel(service_name: str):
    """Setup OpenTelemetry tracing, metrics, and logging"""
    otel_endpoint = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
    deployment_env = os.getenv("DEPLOYMENT_ENVIRONMENT", "wellsfargo-demo-prod")
    service_namespace = os.getenv("SERVICE_NAMESPACE", "wire-transfer")
    
    resource = Resource.create({
        "service.name": service_name,
        "service.namespace": service_namespace,
        "deployment.environment": deployment_env,
        "service.version": "1.0.0",
    })
    
    # Tracing
    tracer_provider = TracerProvider(resource=resource)
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(endpoint=f"{otel_endpoint}/v1/traces"))
    )
    trace.set_tracer_provider(tracer_provider)
    
    # Metrics
    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[PeriodicExportingMetricReader(
            OTLPMetricExporter(endpoint=f"{otel_endpoint}/v1/metrics"),
            export_interval_millis=30000,
        )],
    )
    metrics.set_meter_provider(meter_provider)
    
    # Logging with OTel
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(endpoint=f"{otel_endpoint}/v1/logs"))
    )
    
    # Configure Python logging to use OTel handler
    handler = LoggingHandler(logger_provider=logger_provider)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s [%(name)s] %(levelname)s %(message)s",
        handlers=[handler, logging.StreamHandler()],
    )
    
    # Instrument logging to inject trace context
    LoggingInstrumentor().instrument(set_logging_format=True)
    
    return trace.get_tracer(service_name), metrics.get_meter(service_name)
