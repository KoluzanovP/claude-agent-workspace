FROM python:3.11-slim

# System deps for psycopg2-binary runtime and healthcheck tooling
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python deps first for better layer caching
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# Copy application code
COPY . .

EXPOSE 8000

# Default command runs the FastAPI app. docker-compose overrides this for the
# model-server service.
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
