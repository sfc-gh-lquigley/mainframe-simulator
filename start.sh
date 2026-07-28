#!/bin/bash
# Quick start script for local testing

echo "===================================================="
echo "Wells Fargo Wire Transfer Demo - Quick Start"
echo "===================================================="
echo ""

# Check prerequisites
echo "Checking prerequisites..."

if ! command -v docker &> /dev/null; then
    echo "❌ Docker not found. Please install Docker Desktop."
    exit 1
fi

if ! command -v docker-compose &> /dev/null; then
    echo "❌ docker-compose not found. Please install Docker Compose."
    exit 1
fi

echo "✓ Docker found"
echo "✓ docker-compose found"
echo ""

# Check environment variables
if [ -z "$OBSERVE_CUSTOMER_ID" ]; then
    echo "❌ OBSERVE_CUSTOMER_ID not set"
    echo "   Run: export OBSERVE_CUSTOMER_ID=your_customer_id"
    exit 1
fi

if [ -z "$OBSERVE_TOKEN" ]; then
    echo "❌ OBSERVE_TOKEN not set"
    echo "   Run: export OBSERVE_TOKEN=your_datastream_token"
    exit 1
fi

echo "✓ OBSERVE_CUSTOMER_ID set"
echo "✓ OBSERVE_TOKEN set"
echo ""

# Build and start services
echo "Building and starting services..."
echo "(This may take a few minutes on first run)"
echo ""

docker-compose up -d --build

echo ""
echo "===================================================="
echo "Services starting..."
echo "===================================================="
echo ""
echo "Implemented services:"
echo "  ✓ Wire Orchestrator:  http://localhost:8000"
echo "  ✓ Auth Service:       http://localhost:8001"
echo "  ✓ Fraud Service:      http://localhost:8002"
echo "  ✓ Mainframe API:      http://localhost:8005"
echo "  ✓ OTel Collector:     http://localhost:4318"
echo "  ✓ Kafka:              localhost:19092"
echo "  ✓ Redis:              localhost:6379"
echo ""
echo "Waiting for services to be ready..."
sleep 10

# Health check
echo ""
echo "Health checks:"
curl -s http://localhost:8000/health | grep -q "healthy" && echo "  ✓ Wire Orchestrator: healthy" || echo "  ✗ Wire Orchestrator: not ready"
curl -s http://localhost:8001/health | grep -q "healthy" && echo "  ✓ Auth Service: healthy" || echo "  ✗ Auth Service: not ready"
curl -s http://localhost:8002/health | grep -q "healthy" && echo "  ✓ Fraud Service: healthy" || echo "  ✗ Fraud Service: not ready"
curl -s http://localhost:8005/health | grep -q "healthy" && echo "  ✓ Mainframe API: healthy" || echo "  ✗ Mainframe API: not ready"

echo ""
echo "===================================================="
echo "Next steps:"
echo "===================================================="
echo ""
echo "1. Start traffic generator:"
echo "   cd traffic-generator"
echo "   pip install -r requirements.txt"
echo "   python generate_traffic.py"
echo ""
echo "2. View logs:"
echo "   docker-compose logs -f wire-orchestrator"
echo "   docker-compose logs -f mainframe-api   # z/OS style logs"
echo ""
echo "3. View in Observe:"
echo "   - Service map: service.namespace = \"wire-transfer\""
echo "   - Traces: service.name = \"wire-orchestrator\""
echo "   - Mainframe correlation: See DEPLOYMENT.md for SQL"
echo ""
echo "4. Test single wire transfer:"
echo "   curl -X POST http://localhost:8000/api/v1/wire-transfer \\"
echo "     -H 'Content-Type: application/json' \\"
echo "     -d '{"
echo "       \"customer_id\": \"CUST-1234\","
echo "       \"source_account\": \"1234567890\","
echo "       \"destination_account\": \"9876543210\","
echo "       \"destination_bank_swift\": \"WFBIUS6S\","
echo "       \"beneficiary_name\": \"Test Corp\","
echo "       \"amount\": 50000.00,"
echo "       \"currency\": \"USD\","
echo "       \"purpose\": \"Test payment\""
echo "     }'"
echo ""
echo "5. Stop services:"
echo "   docker-compose down"
echo ""
echo "===================================================="
echo "Happy demoing!"
echo "===================================================="
