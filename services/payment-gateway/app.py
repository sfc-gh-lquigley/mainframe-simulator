#!/usr/bin/env python3
"""
Payment Gateway Service

Simulates SWIFT network integration for wire transfer submission.
"""
import os
import sys
import random
import asyncio
import logging
from datetime import datetime, timezone
from contextlib import asynccontextmanager

from fastapi import FastAPI
from pydantic import BaseModel
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.trace import SpanKind, StatusCode
from opentelemetry import trace

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared_otel import setup_otel

SERVICE_NAME = "payment-gateway"
SWIFT_TIMEOUT_RATE = float(os.getenv("SWIFT_TIMEOUT_RATE", "0.05"))  # 5%
SWIFT_LATENCY_MIN_MS = int(os.getenv("SWIFT_LATENCY_MIN_MS", "1000"))
SWIFT_LATENCY_MAX_MS = int(os.getenv("SWIFT_LATENCY_MAX_MS", "3000"))

tracer, meter = setup_otel(SERVICE_NAME)
log = logging.getLogger(__name__)


class PaymentRequest(BaseModel):
    wire_transfer_id: str
    source_account: str
    destination_account: str
    destination_bank_swift: str
    beneficiary_name: str
    amount: float
    currency: str
    purpose: str


class PaymentResponse(BaseModel):
    status: str
    message: str
    wire_transfer_id: str
    swift_message_id: str = None
    network_latency_ms: int = None


async def simulate_latency():
    """Simulate SWIFT network latency"""
    latency_ms = random.randint(SWIFT_LATENCY_MIN_MS, SWIFT_LATENCY_MAX_MS)
    await asyncio.sleep(latency_ms / 1000.0)
    return latency_ms


def generate_swift_message_id() -> str:
    """Generate SWIFT MT103 message ID"""
    now = datetime.now(timezone.utc)
    random_part = ''.join(random.choices('ABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789', k=8))
    return f"MT103-{now.strftime('%Y%m%d')}-{random_part}"


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info(f"Starting {SERVICE_NAME}")
    yield
    log.info(f"Shutting down {SERVICE_NAME}")


app = FastAPI(title="Payment Gateway Service", version="1.0.0", lifespan=lifespan)
FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
async def health():
    return {"status": "healthy", "service": SERVICE_NAME}


@app.post("/payment/submit-swift", response_model=PaymentResponse)
async def submit_swift(request: PaymentRequest):
    """
    Submit wire transfer to SWIFT network.
    
    Simulates MT103 message submission with realistic:
    - Network latency (1-3 seconds)
    - Timeout errors (5%)
    - SWIFT message ID generation
    """
    span = trace.get_current_span()
    span.set_attribute("wire.transfer_id", request.wire_transfer_id)
    span.set_attribute("wire.amount", request.amount)
    span.set_attribute("swift.destination_bank", request.destination_bank_swift)
    span.set_attribute("payment.network", "SWIFT")
    
    log.info("SWIFT payment submission started", extra={
        "wire_transfer_id": request.wire_transfer_id,
        "amount": request.amount,
        "currency": request.currency,
        "destination_bank": request.destination_bank_swift,
    })
    
    # Simulate SWIFT network timeout
    if random.random() < SWIFT_TIMEOUT_RATE:
        log.error("SWIFT network timeout", extra={
            "wire_transfer_id": request.wire_transfer_id,
            "destination_bank": request.destination_bank_swift,
        })
        span.set_status(StatusCode.ERROR, "SWIFT network timeout")
        span.set_attribute("swift.error", "timeout")
        
        return PaymentResponse(
            status="failed",
            message="SWIFT network timeout",
            wire_transfer_id=request.wire_transfer_id,
        )
    
    # Simulate SWIFT network latency
    latency_ms = await simulate_latency()
    
    # Generate SWIFT message ID
    swift_message_id = generate_swift_message_id()
    
    span.set_attribute("swift.message_id", swift_message_id)
    span.set_attribute("swift.latency_ms", latency_ms)
    span.set_attribute("swift.message_type", "MT103")
    span.set_status(StatusCode.OK)
    
    log.info("SWIFT payment submitted successfully", extra={
        "wire_transfer_id": request.wire_transfer_id,
        "swift_message_id": swift_message_id,
        "latency_ms": latency_ms,
        "destination_bank": request.destination_bank_swift,
        "message_type": "MT103",
    })
    
    return PaymentResponse(
        status="submitted",
        message="Payment submitted to SWIFT network",
        wire_transfer_id=request.wire_transfer_id,
        swift_message_id=swift_message_id,
        network_latency_ms=latency_ms,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8006)
