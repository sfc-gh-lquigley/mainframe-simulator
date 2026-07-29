#!/usr/bin/env python3
"""
Load Generator for Wire Transfer Demo

Generates realistic banking traffic with:
- Varied account numbers (forces cache misses, mainframe visibility)
- Random amounts, purposes, beneficiaries
- Realistic timing (3-6 seconds between requests)
- Error resilience (continues on auth/fraud failures)

NO OpenTelemetry instrumentation - this is a client, not a service.
"""
import os
import time
import random
import logging
from datetime import datetime
import requests

# Configuration
TARGET_URL = os.getenv("TARGET_URL", "http://api-gateway:9000/wire-transfer")
REQUESTS_PER_MINUTE_MIN = int(os.getenv("REQUESTS_PER_MINUTE_MIN", "10"))
REQUESTS_PER_MINUTE_MAX = int(os.getenv("REQUESTS_PER_MINUTE_MAX", "20"))
ACCOUNT_POOL_SIZE = int(os.getenv("ACCOUNT_POOL_SIZE", "50"))

# Setup logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger(__name__)

# Statistics
stats = {
    "total_requests": 0,
    "success": 0,
    "auth_failed": 0,
    "fraud_rejected": 0,
    "insufficient_funds": 0,
    "compliance_hold": 0,
    "errors": 0,
}


# Account pools for realistic variation
def generate_customer_id():
    """Generate customer ID from pool"""
    return f"CUST-{random.randint(1000, 1099)}"


def generate_source_account():
    """Generate source account from pool of 50 unique accounts"""
    account_id = random.randint(1, ACCOUNT_POOL_SIZE)
    return f"45321234567{account_id:05d}"  # 16 digits


def generate_destination_account():
    """Generate random destination account"""
    return f"{random.randint(1000000000, 9999999999)}"


def generate_swift_code():
    """Generate realistic SWIFT code"""
    swift_codes = [
        "CHASUS33",  # Chase
        "WFBIUS6S",  # Wells Fargo
        "BOFAUS3N",  # Bank of America
        "CITIUS33",  # Citibank
        "PNBPUS3NNYC",  # PNC Bank
        "USBKUS44",  # US Bank
        "CAPOUS44",  # Capital One
        "FTBCUS3C",  # Fifth Third Bank
    ]
    return random.choice(swift_codes)


def generate_beneficiary_name():
    """Generate realistic beneficiary name"""
    beneficiaries = [
        "Acme Corporation",
        "Tech Supplies Inc",
        "Global Logistics Ltd",
        "Manufacturing Partners",
        "Consulting Services Group",
        "Equipment Rentals Co",
        "Professional Services LLC",
        "International Trading Corp",
        "Software Solutions Inc",
        "Construction Materials Ltd",
        "Medical Equipment Supply",
        "Automotive Parts Distributor",
        "Office Furniture Wholesaler",
        "Industrial Equipment Inc",
        "Telecommunications Provider",
    ]
    return random.choice(beneficiaries)


def generate_purpose():
    """Generate realistic wire purpose"""
    purposes = [
        "Invoice payment INV-2024-12345",
        "Vendor payment for services",
        "Equipment purchase order",
        "Consulting fees Q4 2024",
        "International supplier payment",
        "Treasury operation",
        "Capital investment",
        "Loan repayment",
        "Real estate transaction",
        "Supply chain payment",
        "Professional services",
        "Contractor payment",
        "Inventory purchase",
        "Software license renewal",
        "Legal fees",
    ]
    return random.choice(purposes)


def generate_amount():
    """Generate realistic wire transfer amount"""
    # Most transfers are small-medium, some are large
    if random.random() < 0.7:  # 70% small-medium
        return round(random.uniform(5000, 50000), 2)
    elif random.random() < 0.9:  # 20% medium-large
        return round(random.uniform(50000, 150000), 2)
    else:  # 10% large
        return round(random.uniform(150000, 500000), 2)


def generate_wire_transfer_request():
    """Generate a realistic wire transfer request"""
    return {
        "customer_id": generate_customer_id(),
        "source_account": generate_source_account(),
        "destination_account": generate_destination_account(),
        "destination_bank_swift": generate_swift_code(),
        "beneficiary_name": generate_beneficiary_name(),
        "amount": generate_amount(),
        "currency": "USD",
        "purpose": generate_purpose(),
    }


def send_wire_transfer():
    """Send a single wire transfer request"""
    payload = generate_wire_transfer_request()
    
    stats["total_requests"] += 1
    
    log.info(f"Sending wire transfer: customer={payload['customer_id']} " +
             f"account={payload['source_account']} amount=${payload['amount']:,.2f}")
    
    try:
        response = requests.post(TARGET_URL, json=payload, timeout=65)
        
        if response.status_code == 200:
            result = response.json()
            status = result.get("status", "UNKNOWN")
            
            if status == "SUCCESS":
                stats["success"] += 1
                log.info(f"✓ SUCCESS: {result.get('wire_transfer_id')} - {result.get('message')}")
            elif "auth" in result.get("message", "").lower():
                stats["auth_failed"] += 1
                log.warning(f"✗ AUTH_FAILED: {result.get('message')}")
            elif "fraud" in result.get("message", "").lower():
                stats["fraud_rejected"] += 1
                log.warning(f"✗ FRAUD_REJECTED: {result.get('message')}")
            elif "insufficient" in result.get("message", "").lower():
                stats["insufficient_funds"] += 1
                log.warning(f"✗ INSUFFICIENT_FUNDS: {result.get('message')}")
            elif "compliance" in result.get("message", "").lower():
                stats["compliance_hold"] += 1
                log.warning(f"✗ COMPLIANCE_HOLD: {result.get('message')}")
            else:
                log.info(f"Response: {status} - {result.get('message')}")
        
        else:
            stats["errors"] += 1
            log.error(f"✗ HTTP {response.status_code}: {response.text}")
    
    except requests.exceptions.Timeout:
        stats["errors"] += 1
        log.error("✗ Request timeout after 65 seconds")
    
    except requests.exceptions.RequestException as e:
        stats["errors"] += 1
        log.error(f"✗ Request failed: {str(e)}")
    
    except Exception as e:
        stats["errors"] += 1
        log.error(f"✗ Unexpected error: {str(e)}", exc_info=True)


def print_stats():
    """Print current statistics"""
    total = stats["total_requests"]
    if total == 0:
        return
    
    log.info("=" * 60)
    log.info(f"STATISTICS (total requests: {total})")
    log.info(f"  Success:           {stats['success']:4d} ({stats['success']/total*100:5.1f}%)")
    log.info(f"  Auth failed:       {stats['auth_failed']:4d} ({stats['auth_failed']/total*100:5.1f}%)")
    log.info(f"  Fraud rejected:    {stats['fraud_rejected']:4d} ({stats['fraud_rejected']/total*100:5.1f}%)")
    log.info(f"  Insufficient funds:{stats['insufficient_funds']:4d} ({stats['insufficient_funds']/total*100:5.1f}%)")
    log.info(f"  Compliance hold:   {stats['compliance_hold']:4d} ({stats['compliance_hold']/total*100:5.1f}%)")
    log.info(f"  Errors:            {stats['errors']:4d} ({stats['errors']/total*100:5.1f}%)")
    log.info("=" * 60)


def main():
    """Main load generation loop"""
    log.info("=" * 60)
    log.info("Wire Transfer Load Generator Starting")
    log.info(f"Target URL: {TARGET_URL}")
    log.info(f"Requests per minute: {REQUESTS_PER_MINUTE_MIN}-{REQUESTS_PER_MINUTE_MAX}")
    log.info(f"Account pool size: {ACCOUNT_POOL_SIZE}")
    log.info("=" * 60)
    
    # Wait a bit for other services to start
    log.info("Waiting 15 seconds for services to start...")
    time.sleep(15)
    
    request_count = 0
    stats_interval = 10  # Print stats every 10 requests
    
    while True:
        try:
            # Send request
            send_wire_transfer()
            request_count += 1
            
            # Print stats periodically
            if request_count % stats_interval == 0:
                print_stats()
            
            # Calculate delay for target rate
            # Convert requests per minute to delay in seconds
            target_rpm = random.uniform(REQUESTS_PER_MINUTE_MIN, REQUESTS_PER_MINUTE_MAX)
            delay_seconds = 60.0 / target_rpm
            
            # Add jitter (±20%)
            jitter = random.uniform(0.8, 1.2)
            actual_delay = delay_seconds * jitter
            
            log.debug(f"Sleeping {actual_delay:.2f}s (target: {target_rpm:.1f} req/min)")
            time.sleep(actual_delay)
        
        except KeyboardInterrupt:
            log.info("\nStopping load generator...")
            print_stats()
            break
        
        except Exception as e:
            log.error(f"Main loop error: {str(e)}", exc_info=True)
            time.sleep(5)  # Wait before retrying


if __name__ == "__main__":
    main()
