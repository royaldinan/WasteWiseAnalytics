FROM python:3.12-slim

# System dependencies:
#  - libpq-dev + gcc: psycopg2-binary generally ships wheels, but keeping
#    build essentials avoids surprises on less common architectures.
#  - curl: used by the HEALTHCHECK below.
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        libpq-dev \
        gcc \
        curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# Install Python dependencies first (separate layer from app code so code
# changes don't invalidate the dependency-install cache layer).
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# App code, scripts, docs, tests, and Alembic migration config/scripts.
COPY app ./app
COPY scripts ./scripts
COPY docs ./docs
COPY tests ./tests
COPY alembic.ini .
COPY alembic ./alembic

# Runs as a non-root user — standard hardening for a government-facing
# deployment (proposal 5.5: "Security and Scalability Considerations").
RUN useradd --create-home --shell /bin/bash wastewise \
    && chown -R wastewise:wastewise /app
USER wastewise

EXPOSE 8000

HEALTHCHECK --interval=30s --timeout=5s --start-period=15s --retries=3 \
    CMD curl -f http://localhost:8000/api/v1/health || exit 1

# Single worker by default — the training scheduler (app/ml/training/scheduler.py)
# runs in-process on startup and should not be duplicated across workers.
# Scale horizontally via multiple containers behind a load balancer instead
# (proposal 5.5: "Scalability is achieved through Docker containerisation,
# enabling horizontal scaling on any cloud provider").
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
