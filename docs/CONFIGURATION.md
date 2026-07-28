# Shared Configuration

## Environment Variables

### All Services
- `OTEL_EXPORTER_OTLP_ENDPOINT`: http://localhost:4318 (local) or OTel collector sidecar
- `OTEL_SERVICE_NAME`: Service-specific name
- `DEPLOYMENT_ENVIRONMENT`: wellsfargo-demo-prod
- `SERVICE_NAMESPACE`: wire-transfer

### Wire Orchestrator
- `AUTH_SERVICE_URL`: http://auth-service:8001
- `FRAUD_SERVICE_URL`: http://fraud-service:8002
- `COMPLIANCE_SERVICE_URL`: http://compliance-service:8003
- `ACCOUNT_SERVICE_URL`: http://account-service:8004
- `PAYMENT_GATEWAY_URL`: http://payment-gateway:8006
- `KAFKA_BROKERS`: broker-1:9092,broker-2:9092

### Account Service
- `MAINFRAME_URL`: http://mainframe-api:8005
- `REDIS_URL`: redis://redis:6379

### Kafka Consumers
- `KAFKA_BROKERS`: broker-1:9092,broker-2:9092
- `KAFKA_TOPIC`: wire-transfers.events
- `KAFKA_GROUP_ID`: Service-specific

## Wire Transfer ID Format

`WTX-{YYYYMMDD}-{RANDOM_6CHAR}`

Example: `WTX-20260128-ABC123`

This ID flows through all services and appears in mainframe logs for correlation.

## Failure Rates (Configurable)

```python
FAILURE_RATES = {
    "auth_mfa_timeout": 0.05,      # 5%
    "fraud_high_risk": 0.10,       # 10%
    "compliance_ofac_match": 0.03, # 3%
    "insufficient_funds": 0.05,    # 5%
    "mainframe_timeout": 0.02,     # 2%
    "mainframe_deadlock": 0.01,    # 1%
    "swift_timeout": 0.05,         # 5%
    "kafka_publish_failure": 0.01, # 1%
}
```

## Latency Ranges (ms)

```python
LATENCY_RANGES = {
    "auth_service": (50, 150),
    "fraud_service": (200, 500),
    "compliance_service": (100, 300),
    "account_service_cache_hit": (10, 30),
    "account_service_cache_miss": (300, 800),  # includes mainframe call
    "mainframe_api": (300, 800),
    "payment_gateway": (1000, 3000),
}
```
