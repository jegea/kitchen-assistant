FROM python:3.13-slim

# Install system dependencies
RUN apt-get update \
    && apt-get install -y --no-install-recommends \
        bash \
        ca-certificates \
        curl \
        git \
    && rm -rf /var/lib/apt/lists/*

# Create the application user
RUN useradd --create-home --shell /bin/bash claude \
    && mkdir -p /claude-config /app \
    && chown claude:claude /claude-config /app

# Install Python dependencies
COPY requirements.txt /tmp/requirements.txt

RUN pip install --no-cache-dir -r /tmp/requirements.txt

# Configure the application user
ENV HOME=/home/claude
ENV PATH="/home/claude/.local/bin:${PATH}"
ENV PYTHONPATH=/app/api

USER claude

# Install Claude Code
RUN curl -fsSL https://claude.ai/install.sh | bash

WORKDIR /app

# Copy API source into the image
COPY --chown=claude:claude . /app/api

EXPOSE 8000

CMD ["uvicorn", "app.main:app", "--app-dir", "/app/api", "--host", "0.0.0.0", "--port", "8000", "--reload"]
