#!/usr/bin/env python3
"""
Wire Transfer Traffic Generator

Generates realistic wire transfer traffic for the Wells Fargo demo.
- 10-50 transactions per minute
- Peak hours: 9am-5pm ET
- Realistic amounts, customer IDs, account numbers
- Deterministic patterns for demo repeatability
"""
import os
import random
import time
import requests
from datetime import datetime, timezone
import json

# Configuration
WIRE_ORCHESTRATOR_URL = os.getenv("WIRE_ORCHESTRATOR_URL", "http://localhost:8000")
MIN_TRANSACTIONS_PER_MINUTE = int(os.getenv("MIN_TPS", "10"))
MAX_TRANSACTIONS_PER_MINUTE = int(os.getenv("MAX_TPS", "50"))

# Wells Fargo SWIFT code
DESTINATION_BANKS = [
    "WFBIUS6S",  # Wells Fargo
    "CHASUS33",  # Chase
    "BOFAUS3N",  # Bank of America
    "CITIUS33",  # Citibank
    "PNCCUS33",  # PNC
]

BENEFICIARY_NAMES = [
    "Acme Corp",
    "TechStart Inc",
    "Global Imports LLC",
    "Smith Industries",
    "Johnson & Associates",
    "Williams Trading Co",
    "Brown Enterprises",
    "Davis Manufacturing",
    "Miller Logistics",
    "Wilson Consulting Group",
]

PURPOSES = [
    "Invoice payment",
    "Vendor payment",
    "Payroll",
    "Contract settlement",
    "Service fees",
    "Equipment purchase",
    "Consulting services",
    "Software license",
    "Real estate transaction",
    "Investment transfer",
]


def generate_customer_id():
    """Generate realistic customer ID"""
    return f"CUST-{random.randint(1, 9999):04d}"


def generate_account_number():
    """Generate realistic account number"""
    return f"{random.randint(1000000000, 9999999999)}"


def generate_amount():
    """Generate realistic wire transfer amount"""
    # Distribution: most transfers are <$100k, some are higher
    distribution = random.random()
    if distribution < 0.60:  # 60% are $1k - $50k
        return round(random.uniform(1000, 50000), 2)
    elif distribution < 0.85:  # 25% are $50k - $200k
        return round(random.uniform(50000, 200000), 2)
    elif distribution < 0.95:  # 10% are $200k - $500k
        return round(random.uniform(200000, 500000), 2)
    else:  # 5% are $500k - $2M
        return round(random.uniform(500000, 2000000), 2)


def get_transactions_per_minute():
    """
    Calculate transactions per minute based on time of day.
    Peak hours: 9am-5pm ET
    """
    now = datetime.now(timezone.utc)
    hour_utc = now.hour
    
    # Convert to ET (UTC-5)
    hour_et = (hour_utc - 5) % 24
    
    # Peak hours: 9am-5pm ET
    if 9 <= hour_et < 17:
        # Peak: 30-50 TPS
        return random.randint(
            max(MIN_TRANSACTIONS_PER_MINUTE, 30),
            max(MAX_TRANSACTIONS_PER_MINUTE, 50)
        )
    elif 7 <= hour_et < 9 or 17 <= hour_et < 20:
        # Shoulder: 20-35 TPS
        return random.randint(
            max(MIN_TRANSACTIONS_PER_MINUTE, 20),
            min(MAX_TRANSACTIONS_PER_MINUTE, 35)
        )
    else:
        # Off-peak: 10-20 TPS
        return random.randint(
            MIN_TRANSACTIONS_PER_MINUTE,
            min(MAX_TRANSACTIONS_PER_MINUTE, 20)
        )


def create_wire_transfer_request():
    """Generate a wire transfer request"""
    return {
        "customer_id": generate_customer_id(),
        "source_account": generate_account_number(),
        "destination_account": generate_account_number(),
        "destination_bank_swift": random.choice(DESTINATION_BANKS),
        "beneficiary_name": random.choice(BENEFICIARY_NAMES),
        "amount": generate_amount(),
        "currency": "USD",
        "purpose": random.choice(PURPOSES),
    }


def send_wire_transfer(request_data):
    """Send wire transfer to orchestrator"""
    try:
        response = requests.post(
            f"{WIRE_ORCHESTRATOR_URL}/api/v1/wire-transfer",
            json=request_data,
            timeout=30.0
        )
        
        if response.status_code == 200:
            result = response.json()
            print(f"✓ {result['wire_transfer_id']} - {result['status']} - ${request_data['amount']:,.2f}")
            return True
        else:
            print(f"✗ HTTP {response.status_code} - ${request_data['amount']:,.2f}")
            return False
            
    except requests.exceptions.Timeout:
        print(f"✗ TIMEOUT - ${request_data['amount']:,.2f}")
        return False
    except Exception as e:
        print(f"✗ ERROR: {str(e)}")
        return False


def main():
    """Main traffic generation loop"""
    print("=" * 80)
    print("Wire Transfer Traffic Generator - Wells Fargo Demo")
    print("=" * 80)
    print(f"Target: {WIRE_ORCHESTRATOR_URL}")
    print(f"TPS Range: {MIN_TRANSACTIONS_PER_MINUTE}-{MAX_TRANSACTIONS_PER_MINUTE} per minute")
    print("Peak hours: 9am-5pm ET")
    print("=" * 80)
    print()
    
    total_sent = 0
    total_success = 0
    start_time = time.time()
    
    try:
        while True:
            minute_start = time.time()
            
            # Calculate transactions for this minute
            tps = get_transactions_per_minute()
            interval = 60.0 / tps  # seconds between transactions
            
            now = datetime.now(timezone.utc)
            hour_et = (now.hour - 5) % 24
            print(f"\n[{now.strftime('%H:%M:%S')} UTC / {hour_et:02d}:00 ET] Target: {tps} TPS")
            
            # Send transactions for this minute
            for i in range(tps):
                request = create_wire_transfer_request()
                success = send_wire_transfer(request)
                
                total_sent += 1
                if success:
                    total_success += 1
                
                # Wait for next transaction
                time.sleep(interval)
            
            # Summary
            elapsed = time.time() - start_time
            success_rate = (total_success / total_sent * 100) if total_sent > 0 else 0
            print(f"\nTotal: {total_sent} sent, {total_success} success ({success_rate:.1f}%) - Running for {int(elapsed)}s")
            
    except KeyboardInterrupt:
        print("\n\nShutting down traffic generator...")
        elapsed = time.time() - start_time
        print(f"Final stats: {total_sent} sent, {total_success} success in {int(elapsed)}s")


if __name__ == "__main__":
    main()
