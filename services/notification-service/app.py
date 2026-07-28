#!/usr/bin/env python3
"""
Notification Service - Kafka Consumer

Consumes wire transfer events and simulates sending notifications.
"""
import os
import sys
import json
import logging
from kafka import KafkaConsumer

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from shared_otel import setup_otel

SERVICE_NAME = "notification-service"
KAFKA_BROKERS = os.getenv("KAFKA_BROKERS", "localhost:9092").split(",")
KAFKA_TOPIC = os.getenv("KAFKA_TOPIC", "wire-transfers.events")
KAFKA_GROUP_ID = os.getenv("KAFKA_GROUP_ID", "notification-group")

tracer, meter = setup_otel(SERVICE_NAME)
log = logging.getLogger(__name__)


def process_event(event):
    """Process wire transfer event and send notifications"""
    event_type = event.get("event_type")
    wire_transfer_id = event.get("wire_transfer_id")
    customer_id = event.get("customer_id")
    amount = event.get("amount")
    
    log.info("Processing notification", extra={
        "event_type": event_type,
        "wire_transfer_id": wire_transfer_id,
        "customer_id": customer_id,
        "amount": amount,
    })
    
    if event_type == "wire_transfer.completed":
        # Simulate sending email
        log.info("Email notification sent", extra={
            "notification_type": "email",
            "wire_transfer_id": wire_transfer_id,
            "customer_id": customer_id,
            "subject": f"Wire Transfer Completed - {wire_transfer_id}",
        })
        
        # Simulate sending SMS
        log.info("SMS notification sent", extra={
            "notification_type": "sms",
            "wire_transfer_id": wire_transfer_id,
            "customer_id": customer_id,
            "message": f"Your wire transfer of ${amount:,.2f} has been completed.",
        })


def main():
    log.info(f"Starting {SERVICE_NAME}")
    log.info(f"Kafka brokers: {KAFKA_BROKERS}")
    log.info(f"Topic: {KAFKA_TOPIC}")
    log.info(f"Group ID: {KAFKA_GROUP_ID}")
    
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
        log.info("Shutting down notification service")
    finally:
        consumer.close()


if __name__ == "__main__":
    main()
