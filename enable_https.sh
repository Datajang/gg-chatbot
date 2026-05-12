#!/bin/bash
# Visual RAG — HTTPS 활성화 스크립트
# 사전 조건: 도메인이 이 서버 IP를 가리키고 있어야 함
set -e

if [ -z "$1" ]; then
    echo "Usage: sudo bash enable_https.sh <your-domain>"
    echo "  예: sudo bash enable_https.sh example.com"
    exit 1
fi

DOMAIN=$1
CERT_DIR="/home/Seungil/chatbot/nginx/certs"

echo "=========================================="
echo "  HTTPS 활성화: $DOMAIN"
echo "=========================================="

# ─── 1. certbot 설치 ─────────────────────────────────────
echo "[1/3] Installing certbot..."
apt-get update -y
apt-get install -y certbot

# ─── 2. 인증서 발급 (standalone, 포트 80 임시 사용) ─────────
echo "[2/3] Obtaining SSL certificate for $DOMAIN..."
docker-compose -f /home/Seungil/chatbot/docker-compose.yml stop nginx
certbot certonly --standalone -d "$DOMAIN" --non-interactive --agree-tos --email admin@"$DOMAIN"

# ─── 3. 인증서 복사 및 nginx.conf 교체 ─────────────────────
echo "[3/3] Configuring Nginx for HTTPS..."
mkdir -p "$CERT_DIR"
cp /etc/letsencrypt/live/"$DOMAIN"/fullchain.pem "$CERT_DIR"/fullchain.pem
cp /etc/letsencrypt/live/"$DOMAIN"/privkey.pem   "$CERT_DIR"/privkey.pem
chmod 644 "$CERT_DIR"/fullchain.pem
chmod 600 "$CERT_DIR"/privkey.pem

cat > /home/Seungil/chatbot/nginx/nginx.conf << EOF
events {
    worker_connections 1024;
}

http {
    client_max_body_size 100M;

    # HTTP → HTTPS 리다이렉트
    server {
        listen 80;
        server_name $DOMAIN;
        return 301 https://\$host\$request_uri;
    }

    # HTTPS → FastAPI 프록시
    server {
        listen 443 ssl;
        server_name $DOMAIN;

        ssl_certificate     /etc/nginx/certs/fullchain.pem;
        ssl_certificate_key /etc/nginx/certs/privkey.pem;
        ssl_protocols       TLSv1.2 TLSv1.3;
        ssl_ciphers         HIGH:!aNULL:!MD5;

        proxy_read_timeout 200s;
        proxy_connect_timeout 10s;
        proxy_send_timeout 200s;

        location / {
            proxy_pass http://host.docker.internal:8000;
            proxy_set_header Host \$host;
            proxy_set_header X-Real-IP \$remote_addr;
            proxy_set_header X-Forwarded-For \$proxy_add_x_forwarded_for;
            proxy_set_header X-Forwarded-Proto \$scheme;

            add_header X-Frame-Options "SAMEORIGIN";
            add_header X-Content-Type-Options "nosniff";
            add_header Strict-Transport-Security "max-age=31536000";
        }
    }
}
EOF

docker-compose -f /home/Seungil/chatbot/docker-compose.yml start nginx

echo ""
echo "=========================================="
echo "  HTTPS 활성화 완료!"
echo "  접속: https://$DOMAIN"
echo "=========================================="
