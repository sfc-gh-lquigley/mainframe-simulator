#!/usr/bin/env python3
"""
Mainframe API Simulator

Simulates a CICS/DB2 mainframe system with z/OS style logs.
NO OpenTelemetry instrumentation - this represents a legacy system.
"""
import os
import random
import time
from datetime import datetime, timezone
from flask import Flask, request, jsonify
import logging

app = Flask(__name__)

# Configuration
MAINFRAME_TIMEOUT_RATE = float(os.getenv("MAINFRAME_TIMEOUT_RATE", "0.02"))  # 2%
MAINFRAME_DEADLOCK_RATE = float(os.getenv("MAINFRAME_DEADLOCK_RATE", "0.01"))  # 1%
MAINFRAME_LATENCY_MIN_MS = int(os.getenv("MAINFRAME_LATENCY_MIN_MS", "300"))
MAINFRAME_LATENCY_MAX_MS = int(os.getenv("MAINFRAME_LATENCY_MAX_MS", "800"))

# z/OS style logging (NO OTel, NO JSON)
# Format: TIMESTAMP\tLEVEL\tTRANSACTION_ID\tCOMPONENT\tMESSAGE\tKEY=VALUE pairs
class ZOSLogFormatter(logging.Formatter):
    """Custom formatter for z/OS style logs"""
    
    def format(self, record):
        timestamp = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S.%f")[:-3]
        level = record.levelname
        
        # Extract business transaction ID from message
        tx_id = getattr(record, 'transaction_id', 'N/A')
        component = getattr(record, 'component', 'UNKNOWN')
        msg = record.getMessage()
        
        # Build key-value pairs
        kvpairs = []
        for key in ['TXID', 'CUST', 'ACCT', 'QUERY_MS', 'DB2_CORR', 'ERROR_CODE']:
            if hasattr(record, key.lower()):
                kvpairs.append(f"{key}={getattr(record, key.lower())}")
        
        kvpairs_str = '\t'.join(kvpairs) if kvpairs else ''
        
        # Tab-separated format (z/OS style)
        parts = [timestamp, level, tx_id, component, msg]
        if kvpairs_str:
            parts.append(kvpairs_str)
        
        return '\t'.join(parts)


# Configure z/OS style logging
handler = logging.StreamHandler()
handler.setFormatter(ZOSLogFormatter())
log = logging.getLogger('mainframe')
log.setLevel(logging.INFO)
log.addHandler(handler)
log.propagate = False  # Don't propagate to Flask's default logger

# CICS transaction counter
cics_transaction_counter = 100000


def generate_cics_transaction_id():
    """Generate CICS transaction ID"""
    global cics_transaction_counter
    cics_transaction_counter += 1
    return f"CICS-TXN-{cics_transaction_counter:06d}"


def generate_db2_correlation_id():
    """Generate DB2 correlation ID"""
    now = datetime.now(timezone.utc)
    return f"SYSLH{now.strftime('%Y%m%d%H%M%S')}"


def simulate_latency():
    """Simulate mainframe processing time"""
    latency_ms = random.randint(MAINFRAME_LATENCY_MIN_MS, MAINFRAME_LATENCY_MAX_MS)
    time.sleep(latency_ms / 1000.0)
    return latency_ms


def get_account_balance(account_number: str) -> float:
    """Simulate DB2 account balance query"""
    # Generate deterministic balance based on account number
    seed = int(account_number) if account_number.isdigit() else hash(account_number)
    random.seed(seed)
    balance = random.uniform(10000, 1000000)
    random.seed()  # Reset seed
    return round(balance, 2)


@app.route('/health', methods=['GET'])
def health():
    """Health check (minimal, no fancy logging)"""
    return jsonify({"status": "healthy", "service": "mainframe-api"})


@app.route('/cics/query-account', methods=['POST'])
def query_account():
    """
    CICS transaction to query account balance.
    
    This simulates a mainframe CICS/DB2 system with realistic:
    - z/OS style tab-separated logs
    - Business transaction ID logging (for correlation)
    - CICS transaction IDs
    - DB2 correlation IDs
    - Mainframe-typical latencies and error patterns
    """
    data = request.get_json()
    
    # Extract business transaction ID (passed from upstream services)
    wire_transfer_id = data.get('transaction_id', 'UNKNOWN')
    customer_id = data.get('customer_id', 'UNKNOWN')
    account_number = data.get('account_number', 'UNKNOWN')
    
    # Generate CICS transaction ID
    cics_txn_id = generate_cics_transaction_id()
    db2_corr_id = generate_db2_correlation_id()
    
    # Log request received (z/OS style)
    log.info(
        "Query account balance",
        extra={
            'transaction_id': cics_txn_id,
            'component': 'DB2CONN',
            'txid': wire_transfer_id,
            'cust': customer_id,
            'acct': account_number,
            'db2_corr': db2_corr_id,
        }
    )
    
    # Simulate timeout
    if random.random() < MAINFRAME_TIMEOUT_RATE:
        log.error(
            "DB2 query timeout",
            extra={
                'transaction_id': cics_txn_id,
                'component': 'DB2CONN',
                'txid': wire_transfer_id,
                'error_code': 'SQLCODE=-911',
                'db2_corr': db2_corr_id,
            }
        )
        time.sleep(5.5)  # Simulate long timeout
        return jsonify({
            "status": "error",
            "error_code": "TIMEOUT",
            "message": "DB2 query timeout (SQLCODE -911)",
            "cics_transaction_id": cics_txn_id,
        }), 504
    
    # Simulate deadlock
    if random.random() < MAINFRAME_DEADLOCK_RATE:
        log.error(
            "DB2 deadlock detected",
            extra={
                'transaction_id': cics_txn_id,
                'component': 'DB2CONN',
                'txid': wire_transfer_id,
                'error_code': 'SQLCODE=-913',
                'db2_corr': db2_corr_id,
            }
        )
        return jsonify({
            "status": "error",
            "error_code": "DEADLOCK",
            "message": "DB2 deadlock (SQLCODE -913)",
            "cics_transaction_id": cics_txn_id,
        }), 503
    
    # Simulate processing time
    query_time_ms = simulate_latency()
    
    # Get account balance
    balance = get_account_balance(account_number)
    
    # Log successful query (z/OS style)
    log.info(
        "Account balance retrieved",
        extra={
            'transaction_id': cics_txn_id,
            'component': 'DB2CONN',
            'txid': wire_transfer_id,
            'cust': customer_id,
            'acct': account_number,
            'query_ms': query_time_ms,
            'db2_corr': db2_corr_id,
        }
    )
    
    return jsonify({
        "status": "success",
        "account_number": account_number,
        "balance": balance,
        "currency": "USD",
        "cics_transaction_id": cics_txn_id,
        "db2_correlation_id": db2_corr_id,
        "query_time_ms": query_time_ms,
    }), 200


if __name__ == '__main__':
    log.info(
        "Mainframe API starting",
        extra={
            'transaction_id': 'SYSTEM',
            'component': 'STARTUP',
        }
    )
    app.run(host='0.0.0.0', port=8005, debug=False)
