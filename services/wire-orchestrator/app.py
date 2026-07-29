#!/usr/bin/env python3
"""
Wire Transfer Orchestrator Service

Main orchestration service that coordinates wire transfer requests across
multiple downstream services (auth, fraud, compliance, account, payment gateway).
"""
import os
import sys
import random
import asyncio
import logging
from datetime import datetime, timezone
from typing import Optional
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import httpx

# OpenTelemetry imports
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
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.instrumentation.logging import LoggingInstrumentor
from opentelemetry.trace import StatusCode, SpanKind

from kafka import KafkaProducer
import json


# Configuration
OTEL_ENDPOINT = os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT", "http://localhost:4318")
SERVICE_NAME = "wire-orchestrator"
DEPLOYMENT_ENV = os.getenv("DEPLOYMENT_ENVIRONMENT", "banking-demo-prod")
SERVICE_NAMESPACE = os.getenv("SERVICE_NAMESPACE", "wire-transfer")

AUTH_SERVICE_URL = os.getenv("AUTH_SERVICE_URL", "http://auth-service:8001")
FRAUD_SERVICE_URL = os.getenv("FRAUD_SERVICE_URL", "http://fraud-service:8002")
COMPLIANCE_SERVICE_URL = os.getenv("COMPLIANCE_SERVICE_URL", "http://compliance-service:8003")
ACCOUNT_SERVICE_URL = os.getenv("ACCOUNT_SERVICE_URL", "http://account-service:8004")
PAYMENT_GATEWAY_URL = os.getenv("PAYMENT_GATEWAY_URL", "http://payment-gateway:8006")
KAFKA_BROKERS = os.getenv("KAFKA_BROKERS", "localhost:9092").split(",")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "wire-transfers.events")


# Initialize OpenTelemetry
def setup_otel():
    """Setup OTel tracing, metrics, and logging"""
    resource = Resource.create({
        "service.name": SERVICE_NAME,
        "service.namespace": SERVICE_NAMESPACE,
        "deployment.environment": DEPLOYMENT_ENV,
        "service.version": "1.0.0",
    })
    
    # Get Observe token for authentication
    observe_token = os.getenv("OBSERVE_TOKEN", "")
    auth_header = {}
    if observe_token:
        auth_header = {"Authorization": f"Bearer {observe_token}"}
    
    # Tracing
    tracer_provider = TracerProvider(resource=resource)
    trace_headers = {**auth_header, "x-observe-target-package": "Tracing"}
    tracer_provider.add_span_processor(
        BatchSpanProcessor(OTLPSpanExporter(
            endpoint=f"{OTEL_ENDPOINT}/v1/traces",
            headers=trace_headers
        ))
    )
    trace.set_tracer_provider(tracer_provider)
    
    # Metrics
    metric_headers = {**auth_header, "x-observe-target-package": "Metrics"}
    meter_provider = MeterProvider(
        resource=resource,
        metric_readers=[PeriodicExportingMetricReader(
            OTLPMetricExporter(
                endpoint=f"{OTEL_ENDPOINT}/v1/metrics",
                headers=metric_headers
            ),
            export_interval_millis=30000,
        )],
    )
    metrics.set_meter_provider(meter_provider)
    
    # Logging with OTel
    log_headers = {**auth_header, "x-observe-target-package": "Host Explorer"}
    logger_provider = LoggerProvider(resource=resource)
    logger_provider.add_log_record_processor(
        BatchLogRecordProcessor(OTLPLogExporter(
            endpoint=f"{OTEL_ENDPOINT}/v1/logs",
            headers=log_headers
        ))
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
    
    return trace.get_tracer(__name__), metrics.get_meter(__name__)


tracer, meter = setup_otel()

# Metrics
wire_transfer_counter = meter.create_counter(
    "wire_transfers.initiated",
    description="Total wire transfers initiated",
)
wire_transfer_success_counter = meter.create_counter(
    "wire_transfers.success",
    description="Successful wire transfers",
)
wire_transfer_failure_counter = meter.create_counter(
    "wire_transfers.failed",
    description="Failed wire transfers",
)
wire_transfer_duration = meter.create_histogram(
    "wire_transfers.duration_ms",
    description="Wire transfer duration in milliseconds",
)

log = logging.getLogger(__name__)


# Pydantic models
class WireTransferRequest(BaseModel):
    customer_id: str = Field(..., example="CUST-9876")
    source_account: str = Field(..., example="1234567890")
    destination_account: str = Field(..., example="9876543210")
    destination_bank_swift: str = Field(..., example="WFBIUS6S")
    beneficiary_name: str = Field(..., example="Acme Corp")
    amount: float = Field(..., gt=0, example=50000.00)
    currency: str = Field(default="USD", example="USD")
    purpose: str = Field(..., example="Invoice payment")


class WireTransferResponse(BaseModel):
    wire_transfer_id: str
    status: str
    message: str
    timestamp: str
    details: Optional[dict] = None


def generate_wire_transfer_id() -> str:
    """Generate unique wire transfer ID: WTX-YYYYMMDD-RANDOM6"""
    now = datetime.now(timezone.utc)
    date_part = now.strftime("%Y%m%d")
    random_part = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=6))
    return f"WTX-{date_part}-{random_part}"


# Kafka producer (lazy initialization)
kafka_producer = None

def get_kafka_producer():
    global kafka_producer
    if kafka_producer is None:
        kafka_producer = KafkaProducer(
            bootstrap_servers=KAFKA_BROKERS,
            value_serializer=lambda v: json.dumps(v).encode('utf-8'),
        )
    return kafka_producer


async def call_service(client: httpx.AsyncClient, url: str, payload: dict, service_name: str, span_name: str) -> dict:
    """Call downstream service with OTel context propagation"""
    with tracer.start_as_current_span(span_name, kind=SpanKind.CLIENT) as span:
        span.set_attribute("peer.service", service_name)
        span.set_attribute("http.url", url)
        span.set_attribute("http.method", "POST")
        
        try:
            response = await client.post(url, json=payload, timeout=10.0)
            response.raise_for_status()
            result = response.json()
            
            span.set_attribute("http.status_code", response.status_code)
            span.set_status(StatusCode.OK)
            
            return result
        except httpx.HTTPStatusError as e:
            span.set_attribute("http.status_code", e.response.status_code)
            span.set_status(StatusCode.ERROR, f"HTTP {e.response.status_code}")
            log.error(f"{service_name} returned error", extra={
                "status_code": e.response.status_code,
                "response": e.response.text,
            })
            raise
        except Exception as e:
            span.set_status(StatusCode.ERROR, str(e))
            log.error(f"{service_name} call failed", extra={"error": str(e)})
            raise


async def publish_to_kafka(event: dict):
    """Publish event to Kafka with OTel context propagation"""
    with tracer.start_as_current_span("kafka.publish", kind=SpanKind.CLIENT) as span:
        span.set_attribute("messaging.system", "kafka")
        span.set_attribute("messaging.destination", KAFKA_TOPIC)
        
        try:
            producer = get_kafka_producer()
            producer.send(KAFKA_TOPIC, value=event)
            producer.flush(timeout=5)
            span.set_status(StatusCode.OK)
            log.info("Event published to Kafka", extra={"topic": KAFKA_TOPIC})
        except Exception as e:
            span.set_status(StatusCode.ERROR, str(e))
            log.error("Failed to publish to Kafka", extra={"error": str(e)})
            # Don't fail the whole transaction if Kafka is down


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle manager for FastAPI"""
    log.info(f"Starting {SERVICE_NAME}")
    log.info(f"OTel endpoint: {OTEL_ENDPOINT}")
    log.info(f"Deployment environment: {DEPLOYMENT_ENV}")
    yield
    log.info(f"Shutting down {SERVICE_NAME}")
    if kafka_producer:
        kafka_producer.close()


# FastAPI app
app = FastAPI(title="Wire Transfer Orchestrator", version="1.0.0", lifespan=lifespan)

# Instrument FastAPI
FastAPIInstrumentor.instrument_app(app)

# Instrument httpx
HTTPXClientInstrumentor().instrument()


@app.get("/health")
async def health():
    """Health check endpoint"""
    return {"status": "healthy", "service": SERVICE_NAME}


@app.post("/api/v1/wire-transfer", response_model=WireTransferResponse)
async def initiate_wire_transfer(request: WireTransferRequest):
    """
    Initiate a wire transfer.
    
    This endpoint orchestrates the full wire transfer flow:
    1. Auth verification (MFA)
    2. Fraud detection (risk scoring)
    3. Compliance screening (OFAC/AML)
    4. Account debit (balance check + fund hold via mainframe)
    5. Payment network submission (SWIFT)
    6. Event publishing (Kafka)
    """
    start_time = datetime.now(timezone.utc)
    wire_transfer_id = generate_wire_transfer_id()
    
    # Increment counter
    wire_transfer_counter.add(1, {"service": SERVICE_NAME})
    
    # Get current span and add attributes
    span = trace.get_current_span()
    span.set_attribute("wire.transfer_id", wire_transfer_id)
    span.set_attribute("wire.amount", request.amount)
    span.set_attribute("wire.currency", request.currency)
    span.set_attribute("customer.id", request.customer_id)
    span.set_attribute("wire.destination_bank", request.destination_bank_swift)
    
    log.info("Wire transfer initiated", extra={
        "wire_transfer_id": wire_transfer_id,
        "customer_id": request.customer_id,
        "amount": request.amount,
        "currency": request.currency,
        "destination_bank": request.destination_bank_swift,
    })
    
    try:
        async with httpx.AsyncClient() as client:
            # Step 1: Auth verification
            log.info("Calling auth service", extra={"wire_transfer_id": wire_transfer_id})
            auth_result = await call_service(
                client,
                f"{AUTH_SERVICE_URL}/auth/verify",
                {
                    "wire_transfer_id": wire_transfer_id,
                    "customer_id": request.customer_id,
                },
                "auth-service",
                "auth.verify_customer",
            )
            
            if auth_result.get("status") != "success":
                log.warning("Auth verification failed", extra={
                    "wire_transfer_id": wire_transfer_id,
                    "reason": auth_result.get("message"),
                })
                wire_transfer_failure_counter.add(1, {"reason": "auth_failed"})
                return WireTransferResponse(
                    wire_transfer_id=wire_transfer_id,
                    status="REJECTED",
                    message="Authentication failed: " + auth_result.get("message", "Unknown"),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "auth_failed"},
                )
            
            # Step 2: Fraud detection
            log.info("Calling fraud service", extra={"wire_transfer_id": wire_transfer_id})
            fraud_result = await call_service(
                client,
                f"{FRAUD_SERVICE_URL}/fraud/assess-risk",
                {
                    "wire_transfer_id": wire_transfer_id,
                    "customer_id": request.customer_id,
                    "amount": request.amount,
                    "destination_bank": request.destination_bank_swift,
                },
                "fraud-service",
                "fraud.check_risk",
            )
            
            if fraud_result.get("risk_score", 0) > 80:
                log.warning("High fraud risk detected", extra={
                    "wire_transfer_id": wire_transfer_id,
                    "risk_score": fraud_result.get("risk_score"),
                })
                wire_transfer_failure_counter.add(1, {"reason": "fraud_risk"})
                return WireTransferResponse(
                    wire_transfer_id=wire_transfer_id,
                    status="REJECTED",
                    message="High fraud risk detected",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "fraud_risk", "risk_score": fraud_result.get("risk_score")},
                )
            
            # Step 3: Compliance screening
            log.info("Calling compliance service", extra={"wire_transfer_id": wire_transfer_id})
            compliance_result = await call_service(
                client,
                f"{COMPLIANCE_SERVICE_URL}/compliance/screen",
                {
                    "wire_transfer_id": wire_transfer_id,
                    "customer_id": request.customer_id,
                    "beneficiary_name": request.beneficiary_name,
                    "destination_bank": request.destination_bank_swift,
                },
                "compliance-service",
                "compliance.screen",
            )
            
            if compliance_result.get("status") == "HOLD":
                log.warning("Compliance hold", extra={
                    "wire_transfer_id": wire_transfer_id,
                    "reason": compliance_result.get("reason"),
                })
                wire_transfer_failure_counter.add(1, {"reason": "compliance_hold"})
                return WireTransferResponse(
                    wire_transfer_id=wire_transfer_id,
                    status="HOLD",
                    message="Compliance review required: " + compliance_result.get("reason", "Unknown"),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "compliance_hold"},
                )
            
            # Step 4: Account debit (balance check + mainframe)
            log.info("Calling account service", extra={"wire_transfer_id": wire_transfer_id})
            account_result = await call_service(
                client,
                f"{ACCOUNT_SERVICE_URL}/accounts/check-balance",
                {
                    "wire_transfer_id": wire_transfer_id,
                    "customer_id": request.customer_id,
                    "account_number": request.source_account,
                    "amount": request.amount,
                },
                "account-service",
                "account.debit",
            )
            
            if account_result.get("status") != "sufficient":
                log.warning("Insufficient funds", extra={
                    "wire_transfer_id": wire_transfer_id,
                    "available": account_result.get("available_balance"),
                })
                wire_transfer_failure_counter.add(1, {"reason": "insufficient_funds"})
                return WireTransferResponse(
                    wire_transfer_id=wire_transfer_id,
                    status="REJECTED",
                    message="Insufficient funds",
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "insufficient_funds"},
                )
            
            # Step 5: Payment network submission
            log.info("Calling payment gateway", extra={"wire_transfer_id": wire_transfer_id})
            payment_result = await call_service(
                client,
                f"{PAYMENT_GATEWAY_URL}/payment/submit-swift",
                {
                    "wire_transfer_id": wire_transfer_id,
                    "source_account": request.source_account,
                    "destination_account": request.destination_account,
                    "destination_bank_swift": request.destination_bank_swift,
                    "beneficiary_name": request.beneficiary_name,
                    "amount": request.amount,
                    "currency": request.currency,
                    "purpose": request.purpose,
                },
                "payment-gateway",
                "payment.submit",
            )
            
            if payment_result.get("status") != "submitted":
                log.error("Payment submission failed", extra={
                    "wire_transfer_id": wire_transfer_id,
                    "reason": payment_result.get("message"),
                })
                wire_transfer_failure_counter.add(1, {"reason": "payment_failed"})
                return WireTransferResponse(
                    wire_transfer_id=wire_transfer_id,
                    status="FAILED",
                    message="Payment submission failed: " + payment_result.get("message", "Unknown"),
                    timestamp=datetime.now(timezone.utc).isoformat(),
                    details={"reason": "payment_failed"},
                )
        
        # Step 6: Publish event to Kafka
        event = {
            "event_type": "wire_transfer.completed",
            "wire_transfer_id": wire_transfer_id,
            "customer_id": request.customer_id,
            "amount": request.amount,
            "currency": request.currency,
            "timestamp": datetime.now(timezone.utc).isoformat(),
        }
        await publish_to_kafka(event)
        
        # Success
        duration_ms = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000
        wire_transfer_duration.record(duration_ms, {"status": "success"})
        wire_transfer_success_counter.add(1)
        
        log.info("Wire transfer completed successfully", extra={
            "wire_transfer_id": wire_transfer_id,
            "duration_ms": duration_ms,
        })
        
        span.set_status(StatusCode.OK)
        
        return WireTransferResponse(
            wire_transfer_id=wire_transfer_id,
            status="SUCCESS",
            message="Wire transfer completed successfully",
            timestamp=datetime.now(timezone.utc).isoformat(),
            details={
                "swift_message_id": payment_result.get("swift_message_id"),
                "duration_ms": duration_ms,
            },
        )
        
    except Exception as e:
        span.set_status(StatusCode.ERROR, str(e))
        log.error("Wire transfer failed with exception", extra={
            "wire_transfer_id": wire_transfer_id,
            "error": str(e),
        }, exc_info=True)
        wire_transfer_failure_counter.add(1, {"reason": "exception"})
        
        raise HTTPException(status_code=500, detail=f"Wire transfer failed: {str(e)}")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
