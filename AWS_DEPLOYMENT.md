# AWS Deployment - Quick Reference

## Repository
https://github.com/sfc-gh-lquigley/mainframe-simulator

## Prerequisites

1. **AWS CLI configured** with credentials
2. **Terraform 1.5+** installed
3. **Docker** installed (for building images)
4. **Observe account** with datastream token

## Environment Variables

Set these before deploying:

```bash
export OBSERVE_CUSTOMER_ID=your_customer_id
export OBSERVE_TOKEN=your_datastream_token
export AWS_REGION=us-east-1
```

## Deployment Steps

### 1. Clone Repository

```bash
git clone https://github.com/sfc-gh-lquigley/mainframe-simulator.git
cd mainframe-simulator
```

### 2. Deploy Infrastructure (Terraform)

```bash
cd infrastructure/terraform

# Initialize Terraform
terraform init

# Review plan
terraform plan \
  -var="observe_customer_id=$OBSERVE_CUSTOMER_ID" \
  -var="observe_token=$OBSERVE_TOKEN"

# Deploy
terraform apply \
  -var="observe_customer_id=$OBSERVE_CUSTOMER_ID" \
  -var="observe_token=$OBSERVE_TOKEN"
```

**This creates:**
- VPC with public/private subnets, NAT Gateway, Internet Gateway
- ECS cluster (wire-transfer-cluster)
- ECR repositories (10 repos, one per service)
- MSK Kafka cluster (2 broker nodes)
- ElastiCache Redis (1 node)
- Security groups and IAM roles

**Outputs:**
- `vpc_id`
- `ecs_cluster_name`
- `redis_endpoint`
- `msk_bootstrap_brokers`
- `ecr_repositories` (map of service name → ECR URL)

### 3. Build and Push Docker Images

```bash
cd ../../deploy
./build_and_push.sh
```

This builds and pushes:
- wire-orchestrator
- auth-service
- fraud-service
- mainframe-api

**Note**: Remaining services need to be implemented first (see `docs/SERVICE_TEMPLATES.md`)

### 4. Create ECS Task Definitions

For each service, create a task definition JSON file:

**Example: `task-definitions/wire-orchestrator.json`**

```json
{
  "family": "wire-orchestrator",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "arn:aws:iam::ACCOUNT_ID:role/wire-transfer-ecs-execution-role",
  "containerDefinitions": [
    {
      "name": "wire-orchestrator",
      "image": "ACCOUNT_ID.dkr.ecr.us-east-1.amazonaws.com/wire-transfer/wire-orchestrator:latest",
      "portMappings": [
        {
          "containerPort": 8000,
          "protocol": "tcp"
        }
      ],
      "environment": [
        {"name": "OTEL_EXPORTER_OTLP_ENDPOINT", "value": "http://localhost:4318"},
        {"name": "OTEL_SERVICE_NAME", "value": "wire-orchestrator"},
        {"name": "DEPLOYMENT_ENVIRONMENT", "value": "wellsfargo-demo-prod"},
        {"name": "SERVICE_NAMESPACE", "value": "wire-transfer"},
        {"name": "AUTH_SERVICE_URL", "value": "http://auth-service.local:8001"},
        {"name": "FRAUD_SERVICE_URL", "value": "http://fraud-service.local:8002"},
        {"name": "COMPLIANCE_SERVICE_URL", "value": "http://compliance-service.local:8003"},
        {"name": "ACCOUNT_SERVICE_URL", "value": "http://account-service.local:8004"},
        {"name": "PAYMENT_GATEWAY_URL", "value": "http://payment-gateway.local:8006"},
        {"name": "KAFKA_BROKERS", "value": "KAFKA_BROKER_1:9092,KAFKA_BROKER_2:9092"}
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
        {"name": "OBSERVE_CUSTOMER_ID", "value": "YOUR_CUSTOMER_ID"},
        {"name": "OBSERVE_TOKEN", "value": "YOUR_TOKEN"},
        {"name": "DEPLOYMENT_ENVIRONMENT", "value": "wellsfargo-demo-prod"}
      ],
      "mountPoints": [
        {
          "sourceVolume": "otel-config",
          "containerPath": "/etc/otel-collector-config.yaml",
          "readOnly": true
        }
      ]
    }
  ],
  "volumes": [
    {
      "name": "otel-config",
      "host": {
        "sourcePath": "/etc/otel-collector-config.yaml"
      }
    }
  ]
}
```

**Register task definition:**
```bash
aws ecs register-task-definition --cli-input-json file://task-definitions/wire-orchestrator.json
```

### 5. Create ECS Services

**Example:**
```bash
aws ecs create-service \
  --cluster wire-transfer-cluster \
  --service-name wire-orchestrator \
  --task-definition wire-orchestrator:1 \
  --desired-count 1 \
  --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[SUBNET_ID_1,SUBNET_ID_2],securityGroups=[SG_ID],assignPublicIp=DISABLED}"
```

Repeat for all services.

### 6. Deploy Traffic Generator

**Option A: ECS Task (Recommended)**
Create a task definition for traffic generator and run as scheduled task via EventBridge.

**Option B: Lambda**
Package traffic generator as Lambda function with EventBridge schedule (every 1 minute).

### 7. Verify in Observe

1. Go to Observe account
2. Search for `service.namespace = "wire-transfer"`
3. View service map
4. Query traces and logs

## Cost Estimate

**Monthly running costs (~$285):**
- ECS Fargate (10 services × 0.5 vCPU × 1GB × 730 hrs): ~$150
- MSK (2 broker nodes, kafka.t3.small): ~$100
- ElastiCache (1 cache.t3.micro): ~$15
- Data transfer: ~$20
- CloudWatch Logs: ~$5

## Stopping/Starting

**Stop all services (save costs):**
```bash
aws ecs update-service --cluster wire-transfer-cluster --service wire-orchestrator --desired-count 0
# Repeat for all services
```

**Start services:**
```bash
aws ecs update-service --cluster wire-transfer-cluster --service wire-orchestrator --desired-count 1
# Repeat for all services
```

## Troubleshooting

**ECS tasks failing to start?**
```bash
aws ecs describe-tasks --cluster wire-transfer-cluster --tasks TASK_ID
aws logs tail /ecs/wire-transfer/wire-orchestrator --follow
```

**Can't see data in Observe?**
- Check OTel collector sidecar logs
- Verify `OBSERVE_CUSTOMER_ID` and `OBSERVE_TOKEN` are correct
- Check network connectivity from private subnet

**MSK connection issues?**
```bash
# Get MSK bootstrap brokers
aws kafka get-bootstrap-brokers --cluster-arn CLUSTER_ARN
```

## Cleanup

```bash
# Delete ECS services first
aws ecs delete-service --cluster wire-transfer-cluster --service wire-orchestrator --force

# Then destroy infrastructure
cd infrastructure/terraform
terraform destroy \
  -var="observe_customer_id=$OBSERVE_CUSTOMER_ID" \
  -var="observe_token=$OBSERVE_TOKEN"
```

---

**Repository**: https://github.com/sfc-gh-lquigley/mainframe-simulator  
**Documentation**: See README.md and DEPLOYMENT.md  
**Questions**: luke.quigley@snowflake.com
