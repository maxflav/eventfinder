#!/bin/bash
# Setup script for Bay Area Family Events Notifier
# Run this after deployment to configure the application

set -e

APP_DIR="/opt/eventfinder"
cd $APP_DIR

echo "=== Bay Area Family Events Notifier Setup ==="

# Check if .env exists
if [ ! -f ".env" ]; then
    echo "Creating .env from template..."
    cp .env.example .env
    echo ""
    echo "IMPORTANT: Edit .env with your API keys before continuing!"
    echo "  nano $APP_DIR/.env"
    echo ""
    exit 1
fi

# Activate virtual environment
source venv/bin/activate

# Initialize database
echo "Initializing database..."
python main.py init

# Test Telegram connection
echo ""
echo "Testing Telegram connection..."
python main.py test

if [ $? -eq 0 ]; then
    echo ""
    echo "=== Setup Complete ==="
    echo ""
    echo "Start the service with:"
    echo "  sudo systemctl start eventfinder"
    echo "  sudo systemctl enable eventfinder"
    echo ""
    echo "Run a manual collection with:"
    echo "  cd $APP_DIR && ./venv/bin/python main.py run"
else
    echo ""
    echo "Telegram test failed. Please check your bot token and chat ID."
fi
