# =============================================================================
# Dockerfile
# Single-stage build for the scraper system.
#
# Build:  docker build -t scraper-system .
# Run:    docker-compose up
# =============================================================================

FROM python:3.11-slim

# System dependencies required by Playwright/Chromium
RUN apt-get update && apt-get install -y \
    wget \
    curl \
    gnupg \
    libglib2.0-0 \
    libnss3 \
    libnspr4 \
    libatk1.0-0 \
    libatk-bridge2.0-0 \
    libcups2 \
    libdrm2 \
    libdbus-1-3 \
    libxcb1 \
    libxkbcommon0 \
    libx11-6 \
    libxcomposite1 \
    libxdamage1 \
    libxext6 \
    libxfixes3 \
    libxrandr2 \
    libgbm1 \
    libpango-1.0-0 \
    libcairo2 \
    libasound2 \
    fonts-liberation \
    && rm -rf /var/lib/apt/lists/*

# Set working directory
WORKDIR /app

# Copy requirements and install Python dependencies
COPY requirements.txt .
RUN pip install --no-cache-dir playwright aiofiles streamlit pandas

# Install Playwright Chromium browser
RUN playwright install chromium

# Copy project files
COPY . .

# Create data and logs directories
RUN mkdir -p data logs

# Default command — override via docker-compose
CMD ["python", "main.py", "--target", "legalseva", "--max-hours", "10", "--headless", "true"]
