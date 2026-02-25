#!/bin/bash
# Deployment script for Bay Area Family Events Notifier
# Run this on your DigitalOcean droplet

set -e

# Configuration
APP_NAME="eventfinder"
APP_DIR="/opt/$APP_NAME"
APP_USER="eventfinder"
PYTHON_VERSION="3.11"

echo "=== Bay Area Family Events Notifier Deployment ==="

# Check if running as root
if [ "$EUID" -ne 0 ]; then
    echo "Please run as root (sudo)"
    exit 1
fi

# Update system
echo "Updating system packages..."
apt-get update
apt-get upgrade -y

# Install Python and dependencies
echo "Installing Python $PYTHON_VERSION..."
apt-get install -y python${PYTHON_VERSION} python${PYTHON_VERSION}-venv python${PYTHON_VERSION}-dev
apt-get install -y build-essential libxml2-dev libxslt1-dev

# Create app user if doesn't exist
if ! id "$APP_USER" &>/dev/null; then
    echo "Creating user $APP_USER..."
    useradd -r -s /bin/false $APP_USER
fi

# Create app directory
echo "Setting up application directory..."
mkdir -p $APP_DIR
mkdir -p $APP_DIR/data
mkdir -p $APP_DIR/logs

# Copy application files (assumes files are in current directory)
if [ -d "./eventfinder" ]; then
    cp -r ./eventfinder/* $APP_DIR/
else
    echo "Application files not found. Please copy them to $APP_DIR manually."
fi

# Set up virtual environment
echo "Setting up Python virtual environment..."
cd $APP_DIR
python${PYTHON_VERSION} -m venv venv
source venv/bin/activate
pip install --upgrade pip
pip install -r requirements.txt
deactivate

# Set permissions
chown -R $APP_USER:$APP_USER $APP_DIR

# Create systemd service
echo "Creating systemd service..."
cat > /etc/systemd/system/$APP_NAME.service << 'EOF'
[Unit]
Description=Bay Area Family Events Notifier
After=network.target

[Service]
Type=simple
User=eventfinder
Group=eventfinder
WorkingDirectory=/opt/eventfinder
ExecStart=/opt/eventfinder/venv/bin/python main.py scheduler
Restart=always
RestartSec=10
StandardOutput=append:/opt/eventfinder/logs/app.log
StandardError=append:/opt/eventfinder/logs/error.log
Environment=PYTHONUNBUFFERED=1

[Install]
WantedBy=multi-user.target
EOF

# Create log rotation config
cat > /etc/logrotate.d/$APP_NAME << EOF
/opt/$APP_NAME/logs/*.log {
    daily
    missingok
    rotate 14
    compress
    delaycompress
    notifempty
    create 0640 $APP_USER $APP_USER
    sharedscripts
    postrotate
        systemctl reload $APP_NAME > /dev/null 2>&1 || true
    endscript
}
EOF

# Reload systemd
systemctl daemon-reload

echo ""
echo "=== Deployment Complete ==="
echo ""
echo "Next steps:"
echo "1. Edit the configuration file:"
echo "   sudo nano $APP_DIR/.env"
echo ""
echo "2. Test the configuration:"
echo "   cd $APP_DIR && sudo -u $APP_USER venv/bin/python main.py test"
echo ""
echo "3. Start the service:"
echo "   sudo systemctl start $APP_NAME"
echo "   sudo systemctl enable $APP_NAME"
echo ""
echo "4. Check status:"
echo "   sudo systemctl status $APP_NAME"
echo "   tail -f $APP_DIR/logs/app.log"
