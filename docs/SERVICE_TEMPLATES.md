# Wire Transfer Demo - Service Templates

The wire-transfer-demo includes 10 services. The core services have been implemented with full OTel instrumentation. This document provides templates for the remaining services.

## Implemented Services

✅ **wire-orchestrator** (Python FastAPI) - Main orchestrator with full OTel  
✅ **auth-service** (Node.js Express) - Authentication with Pino + OTel  
✅ **fraud-service** (Python FastAPI) - ML risk scoring with OTel  
✅ **mainframe-api** (Python Flask) - Legacy mainframe simulator with z/OS logs (NO OTel)

## Services to Implement (Follow Patterns Above)

### payment-gateway (Python FastAPI)
Similar to fraud-service, add:
- `/payment/submit-swift` endpoint
- Simulates SWIFT MT103 message submission
- 1-3 second latency
- 5% timeout rate
- Returns `swift_message_id`

### compliance-service (Go)
Port: 8003
- `/compliance/screen` endpoint
- OFAC sanctions screening (simulated)
- 3% OFAC match rate → returns status: "HOLD"
- 100-300ms latency
- Use `go.opentelemetry.io/otel` packages

### account-service (Java Spring Boot)
Port: 8004
- `/accounts/check-balance` endpoint
- Calls mainframe-api for balance
- Redis cache (90% hit rate, TTL 5min)
- Returns "sufficient" or "insufficient" status
- Use Spring Boot OTel starter

### Kafka Consumers
Three simple Python consumers:
- **notification-service**: Reads from `wire-transfers.events`, logs "Email sent" / "SMS sent"
- **analytics-service**: Reads from `wire-transfers.events`, logs "Written to data warehouse"
- **audit-service**: Reads from `wire-transfers.events`, logs "Audit trail persisted"

All use `kafka-python` with OTel instrumentation.

## Quick Implementation Guide

### Python FastAPI Template
```python
from shared_otel import setup_otel
from fastapi import FastAPI
from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

SERVICE_NAME = "your-service-name"
tracer, meter = setup_otel(SERVICE_NAME)
app = FastAPI(title=SERVICE_NAME)
FastAPIInstrumentor.instrument_app(app)

@app.post("/your/endpoint")
async def your_endpoint(request: YourRequest):
    span = trace.get_current_span()
    span.set_attribute("wire.transfer_id", request.wire_transfer_id)
    log.info("Processing", extra={"wire_transfer_id": request.wire_transfer_id})
    # ... your logic
    return YourResponse(...)
```

### Go Service Template
```go
import (
    "go.opentelemetry.io/otel"
    "go.opentelemetry.io/otel/exporters/otlp/otlptrace/otlptracehttp"
    "go.opentelemetry.io/contrib/instrumentation/net/http/otelhttp"
)

// Initialize OTel in main()
// Wrap HTTP handlers with otelhttp.NewHandler()
```

### Java Spring Boot
Add to `pom.xml`:
```xml
<dependency>
    <groupId>io.opentelemetry.instrumentation</groupId>
    <artifactId>opentelemetry-spring-boot-starter</artifactId>
</dependency>
```

Set environment variables and Spring Boot auto-instruments.

## Docker Compose for Local Testing

See `docker-compose.yml` in project root.

## Next Steps

1. Implement remaining services using templates above
2. Test locally with Docker Compose
3. Deploy to AWS ECS using Terraform configs
4. Run traffic generator
