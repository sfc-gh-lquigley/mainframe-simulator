#!/usr/bin/env python3
"""
API Gateway Service

Front door for wire transfer system. Provides:
- Rate limiting
- Request/response logging
- Routing to wire-orchestrator
- Health checks
- Full OpenTelemetry instrumentation
"""
import os
import sys
import time
import logging
from datetime import datetime, timezone
from typing import Optional
from contextlib import asynccontextmanager
from collections import defaultdict, deque

from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
import httpx

# Add parent directory to path for shared_otel
sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))
from shared_otel import setup_otel

from opentelemetry import trace
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
from opentelemetry.trace import StatusCode, SpanKind

# Configuration
SERVICE_NAME = "api-gateway"
UPSTREAM_URL = os.getenv("WIRE_ORCHESTRATOR_URL", "http://wire-orchestrator:8000")
RATE_LIMIT_PER_SECOND = int(os.getenv("RATE_LIMIT_PER_SECOND", "100"))
REQUEST_TIMEOUT_SECONDS = int(os.getenv("REQUEST_TIMEOUT_SECONDS", "60"))

# Setup OpenTelemetry
tracer, meter = setup_otel(SERVICE_NAME)

log = logging.getLogger(__name__)

# Metrics
request_counter = meter.create_counter(
    "gateway.requests",
    description="Total requests through gateway",
)
rate_limit_counter = meter.create_counter(
    "gateway.rate_limited",
    description="Requests rejected by rate limiter",
)
upstream_latency = meter.create_histogram(
    "gateway.upstream_latency_ms",
    description="Upstream response time in milliseconds",
)


# Simple in-memory rate limiter using sliding window
class RateLimiter:
    """Token bucket rate limiter per client IP"""
    
    def __init__(self, requests_per_second: int):
        self.requests_per_second = requests_per_second
        self.requests = defaultdict(deque)  # IP -> deque of timestamps
    
    def is_allowed(self, client_ip: str) -> bool:
        """Check if request is allowed under rate limit"""
        now = time.time()
        window_start = now - 1.0  # 1 second window
        
        # Remove old requests outside the window
        client_requests = self.requests[client_ip]
        while client_requests and client_requests[0] < window_start:
            client_requests.popleft()
        
        # Check if under limit
        if len(client_requests) < self.requests_per_second:
            client_requests.append(now)
            return True
        
        return False


rate_limiter = RateLimiter(RATE_LIMIT_PER_SECOND)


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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifecycle manager for FastAPI"""
    log.info(f"Starting {SERVICE_NAME}")
    log.info(f"Upstream URL: {UPSTREAM_URL}")
    log.info(f"Rate limit: {RATE_LIMIT_PER_SECOND} req/sec")
    yield
    log.info(f"Shutting down {SERVICE_NAME}")


# FastAPI app
app = FastAPI(title="Wire Transfer API Gateway", version="1.0.0", lifespan=lifespan)

# Instrument FastAPI
FastAPIInstrumentor.instrument_app(app)

# Instrument httpx
HTTPXClientInstrumentor().instrument()


@app.middleware("http")
async def log_requests(request: Request, call_next):
    """Log all requests with timing"""
    start_time = time.time()
    
    # Get client IP
    client_ip = request.client.host if request.client else "unknown"
    
    log.info(f"Request started: {request.method} {request.url.path}", extra={
        "client_ip": client_ip,
        "method": request.method,
        "path": request.url.path,
    })
    
    response = await call_next(request)
    
    duration_ms = (time.time() - start_time) * 1000
    
    log.info(f"Request completed: {request.method} {request.url.path} -> {response.status_code}", extra={
        "client_ip": client_ip,
        "method": request.method,
        "path": request.url.path,
        "status_code": response.status_code,
        "duration_ms": duration_ms,
    })
    
    return response


@app.get("/health")
async def health():
    """
    Health check endpoint.
    Checks both gateway and upstream wire-orchestrator health.
    """
    gateway_status = {
        "service": SERVICE_NAME,
        "status": "healthy",
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    
    # Check upstream health
    try:
        async with httpx.AsyncClient() as client:
            response = await client.get(f"{UPSTREAM_URL}/health", timeout=5.0)
            upstream_healthy = response.status_code == 200
            gateway_status["upstream"] = {
                "status": "healthy" if upstream_healthy else "unhealthy",
                "status_code": response.status_code,
            }
    except Exception as e:
        gateway_status["upstream"] = {
            "status": "unreachable",
            "error": str(e),
        }
    
    return gateway_status


@app.post("/wire-transfer", response_model=WireTransferResponse)
async def wire_transfer(request_body: WireTransferRequest, request: Request):
    """
    Initiate a wire transfer via the upstream orchestrator.
    
    This endpoint:
    1. Applies rate limiting per client IP
    2. Proxies request to wire-orchestrator
    3. Returns response with full OTel tracing
    """
    # Get client IP
    client_ip = request.client.host if request.client else "unknown"
    
    # Increment request counter
    request_counter.add(1, {"client_ip": client_ip})
    
    # Get current span and add attributes
    span = trace.get_current_span()
    span.set_attribute("client.ip", client_ip)
    span.set_attribute("wire.amount", request_body.amount)
    span.set_attribute("wire.currency", request_body.currency)
    span.set_attribute("customer.id", request_body.customer_id)
    
    # Rate limiting
    if not rate_limiter.is_allowed(client_ip):
        log.warning(f"Rate limit exceeded for {client_ip}")
        rate_limit_counter.add(1, {"client_ip": client_ip})
        span.set_status(StatusCode.ERROR, "Rate limit exceeded")
        raise HTTPException(status_code=429, detail="Rate limit exceeded. Please try again later.")
    
    # Proxy to wire-orchestrator
    upstream_url = f"{UPSTREAM_URL}/api/v1/wire-transfer"
    
    with tracer.start_as_current_span("proxy.wire_orchestrator", kind=SpanKind.CLIENT) as proxy_span:
        proxy_span.set_attribute("peer.service", "wire-orchestrator")
        proxy_span.set_attribute("http.url", upstream_url)
        proxy_span.set_attribute("http.method", "POST")
        
        try:
            start_time = time.time()
            
            async with httpx.AsyncClient() as client:
                response = await client.post(
                    upstream_url,
                    json=request_body.dict(),
                    timeout=REQUEST_TIMEOUT_SECONDS,
                )
            
            duration_ms = (time.time() - start_time) * 1000
            upstream_latency.record(duration_ms, {"status": str(response.status_code)})
            
            proxy_span.set_attribute("http.status_code", response.status_code)
            
            if response.status_code == 200:
                proxy_span.set_status(StatusCode.OK)
                result = response.json()
                log.info(f"Wire transfer proxied successfully", extra={
                    "wire_transfer_id": result.get("wire_transfer_id"),
                    "client_ip": client_ip,
                    "duration_ms": duration_ms,
                })
                return result
            else:
                proxy_span.set_status(StatusCode.ERROR, f"Upstream returned {response.status_code}")
                log.error(f"Upstream error: {response.status_code}", extra={
                    "client_ip": client_ip,
                    "status_code": response.status_code,
                    "response": response.text,
                })
                raise HTTPException(
                    status_code=response.status_code,
                    detail=f"Upstream service error: {response.text}"
                )
        
        except httpx.TimeoutException:
            proxy_span.set_status(StatusCode.ERROR, "Upstream timeout")
            log.error(f"Upstream timeout after {REQUEST_TIMEOUT_SECONDS}s", extra={
                "client_ip": client_ip,
            })
            raise HTTPException(status_code=504, detail="Upstream service timeout")
        
        except httpx.RequestError as e:
            proxy_span.set_status(StatusCode.ERROR, str(e))
            log.error(f"Upstream request failed: {str(e)}", extra={
                "client_ip": client_ip,
                "error": str(e),
            })
            raise HTTPException(status_code=502, detail="Upstream service unavailable")
        
        except Exception as e:
            proxy_span.set_status(StatusCode.ERROR, str(e))
            log.error(f"Unexpected error: {str(e)}", extra={
                "client_ip": client_ip,
                "error": str(e),
            }, exc_info=True)
            raise HTTPException(status_code=500, detail="Internal gateway error")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=9000)
