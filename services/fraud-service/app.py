#!/usr/bin/env python3
"""
Fraud Detection Service

ML-based risk scoring for wire transfers.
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

SERVICE_NAME = "fraud-service"
FRAUD_HIGH_RISK_RATE = float(os.getenv("FRAUD_HIGH_RISK_RATE", "0.10"))  # 10%
FRAUD_LATENCY_MIN_MS = int(os.getenv("FRAUD_LATENCY_MIN_MS", "200"))
FRAUD_LATENCY_MAX_MS = int(os.getenv("FRAUD_LATENCY_MAX_MS", "500"))

tracer, meter = setup_otel(SERVICE_NAME)
log = logging.getLogger(__name__)


class FraudRequest(BaseModel):
    wire_transfer_id: str
    customer_id: str
    amount: float
    destination_bank: str


class FraudResponse(BaseModel):
    status: str
    risk_score: int
    wire_transfer_id: str
    ml_model_version: str
    features_evaluated: list


async def simulate_latency():
    """Simulate ML inference latency"""
    latency_ms = random.randint(FRAUD_LATENCY_MIN_MS, FRAUD_LATENCY_MAX_MS)
    await asyncio.sleep(latency_ms / 1000.0)
    return latency_ms


def calculate_risk_score(amount: float, customer_id: str) -> int:
    """
    Simulate ML model risk scoring.
    In production, this would call a real ML model (e.g., SageMaker endpoint).
    """
    # Simulate risk calculation based on amount and random factors
    base_risk = min(50, int(amount / 10000))  # Higher amount = higher base risk
    random_factor = random.randint(-20, 50)
    risk_score = max(0, min(100, base_risk + random_factor))
    
    # Inject high-risk scenario
    if random.random() < FRAUD_HIGH_RISK_RATE:
        risk_score = random.randint(81, 100)
    
    return risk_score


@asynccontextmanager
async def lifespan(app: FastAPI):
    log.info(f"Starting {SERVICE_NAME}")
    yield
    log.info(f"Shutting down {SERVICE_NAME}")


app = FastAPI(title="Fraud Detection Service", version="1.0.0", lifespan=lifespan)
FastAPIInstrumentor.instrument_app(app)


@app.get("/health")
async def health():
    return {"status": "healthy", "service": SERVICE_NAME}


@app.post("/fraud/assess-risk", response_model=FraudResponse)
async def assess_risk(request: FraudRequest):
    """
    Assess fraud risk for a wire transfer.
    Returns a risk score from 0-100, where >80 is high risk.
    """
    span = trace.get_current_span()
    span.set_attribute("wire.transfer_id", request.wire_transfer_id)
    span.set_attribute("customer.id", request.customer_id)
    span.set_attribute("wire.amount", request.amount)
    
    log.info("Fraud risk assessment started", extra={
        "wire_transfer_id": request.wire_transfer_id,
        "customer_id": request.customer_id,
        "amount": request.amount,
    })
    
    # Simulate ML model inference latency
    latency_ms = await simulate_latency()
    
    # Calculate risk score
    risk_score = calculate_risk_score(request.amount, request.customer_id)
    
    # Simulate feature evaluation
    features = [
        "transaction_amount",
        "time_since_last_transfer",
        "beneficiary_country_risk",
        "velocity_check",
        "historical_patterns",
    ]
    
    status = "high_risk" if risk_score > 80 else "low_risk"
    
    span.set_attribute("fraud.risk_score", risk_score)
    span.set_attribute("fraud.ml_latency_ms", latency_ms)
    span.set_attribute("fraud.status", status)
    
    if risk_score > 80:
        log.warning("High fraud risk detected", extra={
            "wire_transfer_id": request.wire_transfer_id,
            "risk_score": risk_score,
            "latency_ms": latency_ms,
        })
    else:
        log.info("Fraud risk assessment completed", extra={
            "wire_transfer_id": request.wire_transfer_id,
            "risk_score": risk_score,
            "status": status,
            "latency_ms": latency_ms,
        })
    
    span.set_status(StatusCode.OK)
    
    return FraudResponse(
        status=status,
        risk_score=risk_score,
        wire_transfer_id=request.wire_transfer_id,
        ml_model_version="v2.3.1",
        features_evaluated=features,
    )


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8002)
