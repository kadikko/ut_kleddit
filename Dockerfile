FROM registry.hpc.ut.ee/mirror/library/python:3.11-slim

ENV PYTHONDONTWRITEBYTECODE=1
ENV PYTHONUNBUFFERED=1

WORKDIR /app

# Install PostgreSQL deps
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# Install python deps
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application files
COPY main.py /app/main.py
COPY metrics.py /app/metrics.py
COPY metrics_server.py /app/metrics_server.py
COPY src/ /app/src/
COPY init_db.sql /app/init_db.sql

# Create uploads directory
RUN mkdir -p /app/src/uploads

# Expose API port + metrics port
EXPOSE 8000
EXPOSE 9000

# --- RUN UVICORN + METRICS ---
# Uvicorn jookseb port 8000
# Metrics Prometheus server jookseb port 9000 (started from main.py lifespan)
CMD ["uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000"]

