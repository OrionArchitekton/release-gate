# Use an official Python slim image
FROM python:3.11-slim

# Set environment variables
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PORT=8080

# Install system dependencies including curl and Node.js (for npx phoenix-mcp)
RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    gnupg \
    && curl -fsSL https://deb.nodesource.com/setup_20.x | bash - \
    && apt-get install -y --no-install-recommends \
       nodejs \
    && npm install -g @arizeai/phoenix-mcp@latest \
    && apt-get clean \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy dependency definition
COPY pyproject.toml README.md ./

# Install Python dependencies
RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir .

# Copy the rest of the application
COPY app/ ./app/
COPY fixtures/ ./fixtures/

# Expose port 8080 (Cloud Run default)
EXPOSE 8080

# Start the application using uvicorn with direct exec signal handling
CMD exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8080}
