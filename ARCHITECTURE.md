# Wire Transfer Demo - Visual Architecture

## Service Flow

```
┌──────────────┐
│  Customer    │
│  (External)  │
└──────┬───────┘
       │ POST /api/v1/wire-transfer
       ▼
┌──────────────────┐
│  API Gateway /   │
│  Load Balancer   │ (AWS ALB)
└──────┬───────────┘
       │
       ▼
┌─────────────────────────────────────────────────────────────┐
│                    Wire Orchestrator                         │
│                   (Python FastAPI)                           │
│                   Port 8000                                  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  OTel: trace_id, span_id injected into all logs     │  │
│  │  Trace ID: abc123...                                 │  │
│  └──────────────────────────────────────────────────────┘  │
└──┬────────┬────────┬────────┬────────┬─────────────────────┘
   │        │        │        │        │
   │(1)     │(2)     │(3)     │(4)     │(5)
   │        │        │        │        │
   ▼        ▼        ▼        ▼        ▼
┌────┐  ┌─────┐  ┌──────┐  ┌──────┐  ┌────────┐
│Auth│  │Fraud│  │Comp- │  │Acct  │  │Payment │
│    │  │     │  │liance│  │      │  │Gateway │
│8001│  │8002 │  │8003  │  │8004  │  │8006    │
└────┘  └─────┘  └──────┘  └──┬───┘  └────────┘
 Node    Python     Go       Java      Python
  ✓       ✓         ✓         ✓          ✓
OTel    OTel      OTel      OTel       OTel
                              │
                              │ HTTP (business TX ID in payload)
                              ▼
                   ┌──────────────────────┐
                   │  MAINFRAME API       │
                   │  (Python Flask)      │
                   │  Port 8005           │
                   │  ┌────────────────┐  │
                   │  │  NO OTel       │  │
                   │  │  z/OS logs     │  │
                   │  │  Tab-separated │  │
                   │  └────────────────┘  │
                   └──────────────────────┘
                              │
                              │ Logs to stdout
                              ▼
      ┌─────────────────────────────────────────┐
      │  2026-01-28 14:32:02.567\tINFO\t       │
      │  CICS-TXN-001234\tDB2CONN\t             │
      │  Query account balance\t                │
      │  TXID=WTX-20260128-ABC123\t            │
      │  CUST=CUST-9876\tACCT=1234567890\t     │
      │  QUERY_MS=12\tDB2_CORR=SYSLH...        │
      └─────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                    All services emit to                      │
│                                                               │
│              ┌──────────────────────┐                       │
│              │  OTel Collector      │                       │
│              │  Port 4318 (HTTP)    │                       │
│              └──────────┬───────────┘                       │
│                         │ OTLP/HTTP + zstd                   │
│                         ▼                                    │
│              ┌──────────────────────┐                       │
│              │  Observe Ingest      │                       │
│              │  collect.observeinc. │                       │
│              │  com/v2/otel         │                       │
│              └──────────────────────┘                       │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                   Kafka Event Bus                            │
│              (MSK on AWS / Redpanda local)                   │
│                                                               │
│   Topic: wire-transfers.events                              │
│                                                               │
│   ┌─────────┐    ┌──────────┐    ┌────────┐               │
│   │ Notify  │    │Analytics │    │ Audit  │               │
│   │ Service │    │ Service  │    │Service │               │
│   └─────────┘    └──────────┘    └────────┘               │
│     Python          Python          Python                  │
│   (Consumer)      (Consumer)      (Consumer)               │
└─────────────────────────────────────────────────────────────┘
```

## Log-Trace Correlation

### Modern Services (Automatic)
```
LOG ENTRY (wire-orchestrator):
{
  "timestamp": "2026-01-28T14:32:01.234Z",
  "level": "info",
  "service.name": "wire-orchestrator",
  "trace_id": "abc123...",           ← Automatic via OTel
  "span_id": "001",                  ← Automatic via OTel
  "message": "Wire transfer initiated",
  "wire_transfer_id": "WTX-20260128-ABC123"  ← Business ID
}
```

### Mainframe (Business TX ID Correlation)
```
LOG ENTRY (mainframe-api):
2026-01-28 14:32:02.567	INFO	CICS-TXN-001234	DB2CONN	
Query account balance	TXID=WTX-20260128-ABC123	CUST=CUST-9876
                        ^^^^^^^^^^^^^^^^^^^^^^^^
                        Business TX ID for correlation
```

### Join in Observe
```sql
SELECT 
  modern.trace_id,
  modern.message AS modern_log,
  mainframe.message AS mainframe_log
FROM logs modern
LEFT JOIN logs mainframe
  ON modern.attributes:wire_transfer_id::string = 
     mainframe.attributes:txid::string
WHERE modern.service_name = 'wire-orchestrator'
  AND mainframe.service_name = 'mainframe-api'
```

## Trace Timeline (Typical)

```
Time (ms)  Service              Event
─────────────────────────────────────────────────────────
0          wire-orchestrator    ▓ wire_transfer.initiate (SERVER)
50         auth-service         ▓ verify_customer (CLIENT→SERVER)
200        auth-service         └─ MFA verified
200        fraud-service        ▓▓▓ risk_assessment (CLIENT→SERVER)
550        fraud-service        └─ Risk score: 45
550        compliance-service   ▓▓ ofac_check (CLIENT→SERVER)
750        compliance-service   └─ Clear
750        account-service      ▓ check_balance (CLIENT→SERVER)
800        account-service      └─ (Redis cache hit - 50ms)
    OR
800        mainframe-api        ▓▓▓▓▓▓ query_account (NO SPAN)
1400       mainframe-api        └─ Balance retrieved
1400       account-service      └─ Sufficient funds
1400       payment-gateway      ▓▓▓▓▓▓▓▓▓▓ submit_swift (CLIENT→SERVER)
3200       payment-gateway      └─ SWIFT submitted
3200       kafka                ▓ publish event (CLIENT)
3250       wire-orchestrator    └─ Complete
─────────────────────────────────────────────────────────
Total: 3.25 seconds
```

## Failure Scenarios

### 1. High Fraud Risk
```
wire-orchestrator → fraud-service (risk_score: 95)
                    └─ Status: REJECTED
Total time: ~500ms (fast rejection)
```

### 2. Mainframe Timeout
```
wire-orchestrator → account-service → mainframe-api (timeout after 5s)
                                      └─ Error: SQLCODE -911
                    └─ Retry (fails again)
                    └─ Status: FAILED
Total time: ~10s (2 attempts)
```

### 3. Insufficient Funds
```
wire-orchestrator → account-service → mainframe-api (balance: $1,000)
                    └─ Required: $50,000
                    └─ Status: REJECTED
Total time: ~1.5s
```

## AWS Deployment Architecture

```
┌──────────────────────────────────────────────────────────┐
│  VPC (10.0.0.0/16)                                       │
│                                                          │
│  ┌──────────────────────────────────────────────┐      │
│  │  Public Subnet (10.0.0.0/24, 10.0.1.0/24)    │      │
│  │                                                │      │
│  │  ┌─────────────────────┐                      │      │
│  │  │  Application LB      │                      │      │
│  │  │  (HTTPS:443)         │                      │      │
│  │  └──────────┬───────────┘                      │      │
│  └─────────────┼──────────────────────────────────┘      │
│                │                                          │
│  ┌─────────────┼──────────────────────────────────┐      │
│  │  Private Subnet (10.0.10.0/24, 10.0.11.0/24)  │      │
│  │             │                                   │      │
│  │  ┌──────────▼───────────────────┐              │      │
│  │  │  ECS Fargate Tasks           │              │      │
│  │  │  ┌────────────────────────┐  │              │      │
│  │  │  │ wire-orchestrator      │  │              │      │
│  │  │  │ + OTel sidecar         │  │              │      │
│  │  │  └────────────────────────┘  │              │      │
│  │  │  ┌────────────────────────┐  │              │      │
│  │  │  │ auth-service           │  │              │      │
│  │  │  │ + OTel sidecar         │  │              │      │
│  │  │  └────────────────────────┘  │              │      │
│  │  │  ... (8 more services)       │              │      │
│  │  └──────────────────────────────┘              │      │
│  │                                                 │      │
│  │  ┌──────────────────────────────┐              │      │
│  │  │  MSK (Kafka)                 │              │      │
│  │  │  2 broker nodes              │              │      │
│  │  └──────────────────────────────┘              │      │
│  │                                                 │      │
│  │  ┌──────────────────────────────┐              │      │
│  │  │  ElastiCache (Redis)         │              │      │
│  │  │  1 node                      │              │      │
│  │  └──────────────────────────────┘              │      │
│  └─────────────────────────────────────────────────┘      │
└──────────────────────────────────────────────────────────┘
         │
         │ Internet Gateway + NAT Gateway
         ▼
     Internet
```

## Tech Stack Summary

| Component | Technology | Port | Notes |
|-----------|-----------|------|-------|
| Orchestrator | Python FastAPI | 8000 | Main coordinator |
| Auth | Node.js Express | 8001 | Pino + OTel |
| Fraud | Python FastAPI | 8002 | ML simulation |
| Compliance | Go | 8003 | Template provided |
| Account | Java Spring Boot | 8004 | Redis cache, Template |
| Mainframe | Python Flask | 8005 | NO OTel, z/OS logs |
| Payment | Python FastAPI | 8006 | Template provided |
| Consumers | Python | - | Kafka consumers |
| Kafka | MSK/Redpanda | 9092 | Event bus |
| Redis | ElastiCache | 6379 | Account cache |
| OTel Collector | otelcol-contrib | 4318 | Observe export |
