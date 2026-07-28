# Shared constants for all services

DEPLOYMENT_ENV = "wellsfargo-demo-prod"
SERVICE_NAMESPACE = "wire-transfer"

# Wire Transfer ID format: WTX-YYYYMMDD-RANDOM6
WIRE_TRANSFER_ID_PREFIX = "WTX"

# Failure rates (0.0 to 1.0)
FAILURE_RATES = {
    "auth_mfa_timeout": 0.05,
    "fraud_high_risk": 0.10,
    "compliance_ofac_match": 0.03,
    "insufficient_funds": 0.05,
    "mainframe_timeout": 0.02,
    "mainframe_deadlock": 0.01,
    "swift_timeout": 0.05,
    "kafka_publish_failure": 0.01,
}

# Latency ranges in milliseconds (min, max)
LATENCY_RANGES = {
    "auth_service": (50, 150),
    "fraud_service": (200, 500),
    "compliance_service": (100, 300),
    "account_service_cache_hit": (10, 30),
    "account_service_cache_miss": (300, 800),
    "mainframe_api": (300, 800),
    "payment_gateway": (1000, 3000),
}

# Kafka
KAFKA_TOPIC = "wire-transfers.events"
KAFKA_AUDIT_TOPIC = "wire-transfers.audit"

# Redis cache TTL
REDIS_CACHE_TTL_SECONDS = 300  # 5 minutes
