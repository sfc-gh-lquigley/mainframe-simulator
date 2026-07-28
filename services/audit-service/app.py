#!/usr/bin/env python3
"""
Audit Service - Kafka Consumer

Consumes wire transfer events and persists to immutable audit log.
"""
import os
import sys
import json
import logging
from kafka import KafkaConsumer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared_otel import setup_otel

SERVICE_NAME = "audit-service"
KAFKA_BROKERS = os.getenv("KAFKA_BROKERS", "localhost:9092").split(",")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "wire-transfers.events")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "audit-group")

tracer, meter = setup_otel(SERVICE_NAME)
log = logging.getLogger(__name__)


def process_event(event):
    """Process wire transfer event for audit trail"""
    event_type = event.get("event_type")
    wire_transfer_id = event.get("wire_transfer_id")
    customer_id = event.get("customer_id")
    
    log.info("Processing audit event", extra={
        "event_type": event_type,
        "wire_transfer_id": wire_transfer_id,
        "customer_id": customer_id,
    })
    
    if event_type == "wire_transfer.completed":
        # Simulate writing to immutable audit log
        log.info("Written to audit log", extra={
            "audit_system": "ImmutableLedger",
            "wire_transfer_id": wire_transfer_id,
            "customer_id": customer_id,
            "compliance": "BSA/AML",
        })


def main():
    log.info(f"Starting {SERVICE_NAME}")
    log.info(f"Kafka brokers: {KAFKA_BROKERS}")
    log.info(f"Topic: {KAFKA_TOPIC}")
    
    consumer = KafkaConsumer(
        KAFKA_TOPIC,
        bootstrap_servers=KAFKA_BROKERS,
        group_id=KAFKA_GROUP_ID,
        value_deserializer=lambda m: json.loads(m.decode('utf-8')),
        auto_offset_reset='earliest',
    )
    
    log.info("Kafka consumer ready, waiting for messages...")
    
    try:
        for message in consumer:
            try:
                event = message.value
                process_event(event)
            except Exception as e:
                log.error(f"Error processing event: {e}", exc_info=True)
    except KeyboardInterrupt:
        log.info("Shutting down audit service")
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
