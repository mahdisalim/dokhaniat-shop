#!/usr/bin/env bash
# Generate a production .env on the server (never commit the result).
set -euo pipefail
OUT="${1:-.env}"
rand() { python3 -c "import secrets; print(secrets.token_urlsafe(32))"; }
PG_PASS=$(rand)
JWT=$(rand)
ADMIN_PASS=$(rand)
OTP_PEPPER_V=$(rand)
INTERNAL_TOKEN_V=$(rand)
# Branding / naming come from the caller's environment (white-label); neutral defaults.
PROJECT="${COMPOSE_PROJECT_NAME:-marketplace}"
SHOP_DOMAIN_V="${SHOP_DOMAIN:-shop.local}"
ADMIN_DOMAIN_V="${ADMIN_DOMAIN:-admin.$SHOP_DOMAIN_V}"
PGU="${POSTGRES_USER:-marketplace}"
ADMIN_EMAIL_V="${ADMIN_EMAIL:-admin@example.com}"
cat > "$OUT" <<ENVEOF
COMPOSE_PROJECT_NAME=$PROJECT
PUBLIC_BASE_URL=http://$SHOP_DOMAIN_V
ADMIN_BASE_URL=http://$ADMIN_DOMAIN_V
SHOP_DOMAIN=$SHOP_DOMAIN_V
ADMIN_DOMAIN=$ADMIN_DOMAIN_V
NEXT_PUBLIC_API_BASE=/api
POSTGRES_USER=$PGU
POSTGRES_PASSWORD=$PG_PASS
POSTGRES_HOST=postgres
POSTGRES_PORT=5432
AUTH_DATABASE_URL=postgresql+psycopg://$PGU:$PG_PASS@postgres:5432/auth
CATALOG_DATABASE_URL=postgresql+psycopg://$PGU:$PG_PASS@postgres:5432/catalog
ORDERS_DATABASE_URL=postgresql+psycopg://$PGU:$PG_PASS@postgres:5432/orders
PAYMENTS_DATABASE_URL=postgresql+psycopg://$PGU:$PG_PASS@postgres:5432/payments
NOTIFICATIONS_DATABASE_URL=postgresql+psycopg://$PGU:$PG_PASS@postgres:5432/notifications
REDIS_URL=redis://redis:6379/0
JWT_SECRET=$JWT
JWT_ALGORITHM=HS256
JWT_ACCESS_TTL_MINUTES=60
JWT_REFRESH_TTL_DAYS=14
ADMIN_EMAIL=$ADMIN_EMAIL_V
ADMIN_PASSWORD=$ADMIN_PASS
MEDIA_ROOT=/data/media
AUTH_SERVICE_URL=http://auth:8000
CATALOG_SERVICE_URL=http://catalog:8000
ORDERS_SERVICE_URL=http://orders:8000
PAYMENTS_SERVICE_URL=http://payments:8000
PAYMENT_GATEWAY=fake
FAKE_GATEWAY_AUTO_APPROVE=true
OTP_DEV_ECHO=0
OTP_DEV_ECHO_ALLOWLIST=
OTP_PEPPER=$OTP_PEPPER_V
INTERNAL_API_TOKEN=$INTERNAL_TOKEN_V
# Notifications email (Gmail App Password). Empty = devlog until filled.
SMTP_HOST=smtp.gmail.com
SMTP_PORT=587
SMTP_STARTTLS=1
SMTP_USER=
SMTP_PASSWORD=
MAIL_FROM=
# Notifications SMS (Kavenegar). Empty = devlog until filled.
KAVENEGAR_API_KEY=
KAVENEGAR_SENDER=
KAVENEGAR_OTP_TEMPLATE=
ENVEOF
chmod 600 "$OUT"
echo "Wrote $OUT (secrets not printed)"
