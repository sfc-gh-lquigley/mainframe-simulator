#!/bin/bash
# Build and push Docker images to AWS ECR

set -e

AWS_REGION=${AWS_REGION:-us-east-1}
AWS_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
ECR_PREFIX="${AWS_ACCOUNT_ID}.dkr.ecr.${AWS_REGION}.amazonaws.com/wire-transfer"

echo "==================================="
echo "Wire Transfer Demo - Build & Push"
echo "==================================="
echo "AWS Account: $AWS_ACCOUNT_ID"
echo "Region: $AWS_REGION"
echo "ECR Prefix: $ECR_PREFIX"
echo "==================================="

# Login to ECR
echo "Logging in to ECR..."
aws ecr get-login-password --region $AWS_REGION | docker login --username AWS --password-stdin $ECR_PREFIX

# Services to build
SERVICES=(
  "wire-orchestrator"
  "auth-service"
  "fraud-service"
  "compliance-service"
  "account-service"
  "mainframe-api"
  "payment-gateway"
  "notification-service"
  "analytics-service"
  "audit-service"
)

cd ../services

for SERVICE in "${SERVICES[@]}"; do
  echo ""
  echo "Building $SERVICE..."
  docker build -t "${ECR_PREFIX}/${SERVICE}:latest" "$SERVICE/"
  
  echo "Pushing $SERVICE..."
  docker push "${ECR_PREFIX}/${SERVICE}:latest"
  
  echo "✓ $SERVICE pushed"
done

echo ""
echo "==================================="
echo "All images built and pushed!"
echo "==================================="
echo ""
echo "Next steps:"
echo "1. Deploy infrastructure: cd ../infrastructure/terraform && terraform apply"
echo "2. Create ECS task definitions and services"
echo "3. Deploy traffic generator"
