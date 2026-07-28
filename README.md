# Wells Fargo Wire Transfer Demo

A production-realistic wire transfer system with OTel-instrumented microservices, mainframe integration, and proper log-trace correlation for AWS ECS deployment.

## Architecture

```
API Gateway → Wire Orchestrator → [Auth, Fraud, Compliance, Account, Payment Gateway]
                                          ↓
                                    Mainframe (z/OS style logs)
                                          ↓
                                    Kafka Event Bus
                                          ↓
                         [Notification, Analytics, Audit Services]
```

## Services

| Service | Language | Port | OTel | Description |
|---------|----------|------|------|-------------|
| wire-orchestrator | Python FastAPI | 8000 | ✓ | Main orchestrator |
| auth-service | Node.js Express | 8001 | ✓ | Customer auth & MFA |
| fraud-service | Python FastAPI | 8002 | ✓ | ML risk scoring |
| compliance-service | Go | 8003 | ✓ | OFAC/AML screening |
| account-service | Java Spring Boot | 8004 | ✓ | Balance check |
| mainframe-api | Python Flask | 8005 | ✗ | Core banking (CICS/DB2 sim) |
| payment-gateway | Python FastAPI | 8006 | ✓ | SWIFT integration |
| notification-service | Python | - | ✓ | Email/SMS notifications |
| analytics-service | Python | - | ✓ | Data warehouse writes |
| audit-service | Python | - | ✓ | Immutable audit log |

## Trace & Log Correlation

### Modern Services (OTel)
All services except mainframe-api use OTel logger with automatic `trace_id` injection:

```json
{
  "timestamp": "2026-01-28T14:32:01.234Z",
  "level": "info",
  "service.name": "wire-orchestrator",
  "trace_id": "abc123...",
  "span_id": "001",
  "message": "Wire transfer initiated",
  "wire_transfer_id": "WTX-20260128-ABC123"
}
```

### Mainframe (z/OS style)
Mainframe logs business transaction ID but NOT trace_id:

```
2026-01-28 14:32:02.567	INFO	CICS-TXN-001234	DB2CONN	Query account balance	TXID=WTX-20260128-ABC123	CUST=CUST-9876	ACCT=1234567890	QUERY_MS=12	DB2_CORR=SYSLH20260128143202
```

**Correlation**: Join on `wire_transfer_id` (business transaction ID)

## AWS Deployment

```
VPC
├── Public Subnet: ALB
└── Private Subnet: ECS Fargate (all services), MSK (Kafka), ElastiCache (Redis)
```

### Prerequisites
- AWS account with ECS, MSK, ElastiCache permissions
- Terraform 1.5+
- Docker
- Observe account with datastream token

### Deploy

1. Build and push Docker images:
```bash
cd deploy
./build_images.sh
```

2. Deploy infrastructure:
```bash
cd infrastructure/terraform
terraform init
terraform apply
```

3. Start traffic generator:
```bash
cd traffic-generator
python generate_traffic.py
```

## Failure Scenarios

| Scenario | Frequency | Impact |
|----------|-----------|--------|
| MFA timeout | 5% | Rejected |
| High fraud risk | 10% | Rejected |
| OFAC match | 3% | Held |
| Insufficient funds | 5% | Rejected |
| Mainframe timeout | 2% | Retried, then failed |
| DB2 deadlock | 1% | Retried |
| SWIFT timeout | 5% | Retried |

## Traffic Pattern

- 10-50 wire transfers per minute
- Peak hours: 9am-5pm ET
- Realistic amounts: $1k-$500k
- Customer IDs: CUST-0001 to CUST-9999

## Observability

### Service Map
View in Observe: Shows all service dependencies including mainframe as external dependency

### Distributed Traces
Full trace from API Gateway → Mainframe (~1.5-3s)

### Log-Trace Correlation
```sql
-- Modern services (automatic trace_id)
SELECT * FROM logs WHERE trace_id = 'abc123...';

-- Mainframe correlation (business TX ID)
SELECT m.*, mf.*
FROM logs m
LEFT JOIN logs mf ON m.attributes:wire_transfer_id = mf.attributes:transaction_id
WHERE m.trace_id = 'abc123...' AND mf.service_name = 'mainframe-api';
```

## Local Development

Each service includes a README with local dev instructions. Use Docker Compose for local testing:

```bash
docker-compose up
```

## License

Internal demo - Snowflake Inc.
