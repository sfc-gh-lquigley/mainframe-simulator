FROM python:3.11-slim

WORKDIR /app

# Copy shared OTel configuration first
COPY shared_otel.py .

# Copy requirements and install dependencies
COPY api-gateway/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY api-gateway/app.py .

# Expose port
EXPOSE 9000

# Run the application
CMD ["python", "app.py"]
