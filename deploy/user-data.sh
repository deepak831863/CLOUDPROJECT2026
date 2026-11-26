#!/bin/bash
set -euo pipefail

# Fill these non-secret values in the Launch Template user data.
AWS_REGION="ap-south-1"
ARTIFACT_BUCKET="REPLACE_WITH_DEPLOYMENT_BUCKET"
ARTIFACT_KEY="releases/student-management.zip"
UPLOAD_BUCKET="REPLACE_WITH_PRIVATE_UPLOAD_BUCKET"
DB_HOST="REPLACE_WITH_MYSQL_ENDPOINT"
DB_NAME="student_management"
DB_USER="student_app"
SECRET_KEY_PARAMETER="/student-management/prod/secret-key"
DB_PASSWORD_PARAMETER="/student-management/prod/db-password"

dnf install -y python3 python3-pip awscli-2 unzip
id studentapp >/dev/null 2>&1 || useradd --system --home-dir /opt/student-management studentapp
install -d -o studentapp -g studentapp /opt/student-management
cd /opt/student-management

aws s3 cp "s3://${ARTIFACT_BUCKET}/${ARTIFACT_KEY}" /tmp/student-management.zip \
  --region "${AWS_REGION}"
unzip -o /tmp/student-management.zip -d /opt/student-management
rm -f /tmp/student-management.zip

python3 -m venv /opt/student-management/.venv
/opt/student-management/.venv/bin/pip install --no-cache-dir -r requirements.txt
chown -R studentapp:studentapp /opt/student-management

cat > /etc/student-management.env <<EOF
APP_ENV=demo
AWS_REGION=${AWS_REGION}
S3_BUCKET=${UPLOAD_BUCKET}
DB_HOST=${DB_HOST}
DB_PORT=3306
DB_NAME=${DB_NAME}
DB_USER=${DB_USER}
SECRET_KEY_PARAMETER=${SECRET_KEY_PARAMETER}
DB_PASSWORD_PARAMETER=${DB_PASSWORD_PARAMETER}
EOF
chown root:studentapp /etc/student-management.env
chmod 640 /etc/student-management.env

cat > /etc/systemd/system/student-management.service <<'EOF'
[Unit]
Description=Student Management Flask application
After=network-online.target
Wants=network-online.target

[Service]
Type=simple
User=studentapp
Group=studentapp
WorkingDirectory=/opt/student-management
EnvironmentFile=/etc/student-management.env
ExecStart=/opt/student-management/.venv/bin/python deploy/run_server.py
Restart=always
RestartSec=5
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable --now student-management
