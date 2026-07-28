# Wells Fargo Wire Transfer Demo - Deployment Guide

## Quick Start (Local)

### Prerequisites
- Docker & Docker Compose
- Python 3.11+
- Node.js 18+
- Observe account with datastream token

### 1. Set Environment Variables

```bash
export OBSERVE_CUSTOMER_ID=your_customer_id
export OBSERVE_TOKEN=your_datastream_token
```

### 2. Start Services

```bash
cd wire-transfer-demo
docker-compose up -d
```

This starts:
- OTel Collector (ports 4317, 4318)
- Kafka/Redpanda (port 19092)
- Redis (port 6379)
- Wire Orchestrator (port 8000)
- Auth Service (port 8001)
- Fraud Service (port 8002)
- Mainframe API (port 8005)

### 3. Generate Traffic

```bash
cd traffic-generator
pip install -r requirements.txt
python generate_traffic.py
```

### 4. View in Observe

Go to your Observe account and search for:
- Service map: `service.namespace = "wire-transfer"`
- Traces: Filter by `service.name = "wire-orchestrator"`
- Logs with trace correlation:
  ```sql
  SELECT * FROM logs 
  WHERE service_namespace = 'wire-transfer' 
  ORDER BY timestamp DESC
  ```

### 5. Mainframe Log Correlation

Query to join modern logs with mainframe logs via business transaction ID:

```sql
SELECT 
  modern.trace_id,
  modern.service_name AS modern_service,
  modern.message AS modern_message,
  mainframe.message AS mainframe_message,
  mainframe.attributes:query_ms::int AS mainframe_query_ms
FROM logs AS modern
LEFT JOIN logs AS mainframe
  ON modern.attributes:wire_transfer_id::string = 
     mainframe.attributes:txid::string
WHERE modern.trace_id = '<YOUR_TRACE_ID>'
  AND mainframe.service_name = 'mainframe-api'
```

---

## AWS ECS Deployment

### Prerequisites
- AWS CLI configured
- Terraform 1.5+
- AWS account with ECS, MSK, ElastiCache permissions

### 1. Create ECR Repositories

```bash
cd infrastructure/terraform
terraform init
terraform plan
terraform apply
```

This creates:
- VPC with public/private subnets
- ECS cluster
- ECR repositories for all services
- MSK (Kafka) cluster
- ElastiCache (Redis) instance

### 2. Build and Push Docker Images

```bash
cd ../../deploy
./build_and_push.sh
```

### 3. Create ECS Task Definitions

**Note**: ECS task definitions need to be created for each service. Example for wire-orchestrator:

```json
{
  "family": "wire-orchestrator",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "containerDefinitions": [
    {
      "name": "wire-orchestrator",
      "image": "<ECR_URL>/wire-transfer/wire-orchestrator:latest",
      "portMappings": [{"containerPort": 8000}],
      "environment": [
        {"name": "OTEL_EXPORTER_OTLP_ENDPOINT", "value": "http://otel-collector:4318"},
        {"name": "DEPLOYMENT_ENVIRONMENT", "value": "wellsfargo-demo-prod"},
        ...
      ],
      "logConfiguration": {
        "logDriver": "awslogs",
        "options": {
          "awslogs-group": "/ecs/wire-transfer/wire-orchestrator",
          "awslogs-region": "us-east-1",
          "awslogs-stream-prefix": "ecs"
        }
      }
    },
    {
      "name": "otel-collector",
      "image": "otel/opentelemetry-collector-contrib:latest",
      "command": ["--config=/etc/otel-collector-config.yaml"],
      "environment": [
        {"name": "OBSERVE_CUSTOMER_ID", "value": "<YOUR_CUSTOMER_ID>"},
        {"name": "OBSERVE_TOKEN", "value": "<YOUR_TOKEN>"}
      ]
    }
  ]
}
```

### 4. Create ECS Services

Use AWS Console or CLI to create ECS services for each task definition.

### 5. Deploy Traffic Generator

Deploy as ECS task or Lambda function with EventBridge schedule.

---

## Architecture

```
┌─────────────────────────────────────────────────────────┐
│  VPC                                                     │
│  ┌────────────────────────────────────────────────┐    │
│  │  Public Subnet: ALB (port 443)                 │    │
│  └────────────────┬───────────────────────────────┘    │
│                   │                                      │
│  ┌────────────────┼───────────────────────────────┐    │
│  │  Private Subnet                                 │    │
│  │                ▼                                 │    │
│  │  ┌──────────────────────────┐                  │    │
│  │  │  ECS Fargate Services    │                  │    │
│  │  │  • wire-orchestrator     │◄─┐              │    │
│  │  │  • auth-service          │  │              │    │
│  │  │  • fraud-service         │  │ OTel         │    │
│  │  │  • compliance-service    │  │ sidecar      │    │
│  │  │  • account-service       │  │              │    │
│  │  │  • mainframe-api         │  │              │    │
│  │  │  • payment-gateway       │  │              │    │
│  │  │  • consumers (3)         │──┘              │    │
│  │  └──────────────────────────┘                  │    │
│  │                                                 │    │
│  │  MSK (Kafka) ─────────────────────────────    │    │
│  │  ElastiCache (Redis) ──────────────────────    │    │
│  └─────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────┘
                       │
                       ▼ OTLP/HTTP + zstd
                 Observe Ingest
```

---

## Service Details

| Service | Language | Port | Description | OTel |
|---------|----------|------|-------------|------|
| wire-orchestrator | Python FastAPI | 8000 | Main orchestrator | ✓ |
| auth-service | Node.js Express | 8001 | Customer auth & MFA | ✓ |
| fraud-service | Python FastAPI | 8002 | ML risk scoring | ✓ |
| compliance-service | Go | 8003 | OFAC/AML screening | ✓ |
| account-service | Java Spring Boot | 8004 | Balance check (Redis cache) | ✓ |
| mainframe-api | Python Flask | 8005 | CICS/DB2 simulator (z/OS logs) | ✗ |
| payment-gateway | Python FastAPI | 8006 | SWIFT integration | ✓ |
| notification-service | Python | - | Email/SMS (Kafka consumer) | ✓ |
| analytics-service | Python | - | Data warehouse (Kafka consumer) | ✓ |
| audit-service | Python | - | Audit log (Kafka consumer) | ✓ |

---

## Key Features

### Distributed Tracing
- Full trace from API Gateway → Mainframe (~1.5-3s)
- W3C trace context propagation across all services
- Service map showing all dependencies

### Log-Trace Correlation
- **Modern services**: Automatic `trace_id` injection via OTel logger
- **Mainframe**: Correlation via business transaction ID (`wire_transfer_id`)

### Realistic Failure Scenarios
- MFA timeout: 5%
- High fraud risk: 10%
- OFAC match: 3%
- Insufficient funds: 5%
- Mainframe timeout: 2%
- DB2 deadlock: 1%
- SWIFT timeout: 5%

### Traffic Patterns
- 10-50 transactions per minute
- Peak hours: 9am-5pm ET (higher volume)
- Realistic amounts: $1k-$2M
- Deterministic customer IDs, account numbers

---

## Troubleshooting

### Local Testing

**Services not starting?**
```bash
docker-compose logs -f <service-name>
```

**Can't connect to Observe?**
- Check `OBSERVE_CUSTOMER_ID` and `OBSERVE_TOKEN` are set
- Check OTel collector logs: `docker-compose logs otel-collector`

**Mainframe logs not appearing?**
- Mainframe doesn't use OTel - check Docker logs directly:
  ```bash
  docker-compose logs mainframe-api
  ```

### AWS Deployment

**ECS tasks failing to start?**
- Check task execution role has ECR pull permissions
- Check CloudWatch logs for error messages

**Can't see data in Observe?**
- Check OTel collector sidecar environment variables
- Verify network connectivity from private subnet to Observe endpoint

---

## Cost Estimates (AWS)

**Monthly cost (approximate):**
- ECS Fargate (10 services × 0.5 vCPU × 1GB): ~$150
- MSK (2 broker nodes, kafka.t3.small): ~$100
- ElastiCache (1 cache.t3.micro): ~$15
- Data transfer: ~$20
- **Total: ~$285/month**

**Cost optimization:**
- Use ECS Spot for non-production
- Scale down services to 0.25 vCPU
- Use Redpanda on ECS instead of MSK (~$50 savings)

---

## Next Steps

1. ✅ Local testing with Docker Compose
2. ✅ AWS infrastructure with Terraform
3. ⏳ Implement remaining services (compliance, account, payment-gateway, consumers)
4. ⏳ ECS task definitions and services
5. ⏳ Production traffic generator (Lambda + EventBridge)

See `docs/SERVICE_TEMPLATES.md` for implementation templates.
