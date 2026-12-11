# Vendor panel (Phase 1 vendor ecosystem). Same toolchain as the storefront; deployed by compose.vendor.yml.
FROM node:20-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm ci --include=dev --no-audit --no-fund

FROM node:20-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ARG NEXT_PUBLIC_API_BASE=/api
ARG NEXT_PUBLIC_BRAND_NAME=
ARG NEXT_PUBLIC_BRAND_THEME=tobacco-lounge
ARG NEXT_PUBLIC_BRAND_KEY=mkt
ARG NEXT_PUBLIC_SHOP_URL=
ARG NEXT_PUBLIC_BRAND_LOGO=
ARG NEXT_PUBLIC_FEATURE_WALLET=false
ARG NEXT_PUBLIC_FEATURE_WALLET_CREATOR=false
ARG NEXT_PUBLIC_FEATURE_WALLET_OFFERS=false
ENV NEXT_PUBLIC_API_BASE=$NEXT_PUBLIC_API_BASE NEXT_PUBLIC_BRAND_NAME=$NEXT_PUBLIC_BRAND_NAME \
    NEXT_PUBLIC_BRAND_THEME=$NEXT_PUBLIC_BRAND_THEME NEXT_PUBLIC_BRAND_KEY=$NEXT_PUBLIC_BRAND_KEY \
    NEXT_PUBLIC_SHOP_URL=$NEXT_PUBLIC_SHOP_URL NEXT_PUBLIC_BRAND_LOGO=$NEXT_PUBLIC_BRAND_LOGO \
    NEXT_PUBLIC_FEATURE_WALLET=$NEXT_PUBLIC_FEATURE_WALLET \
    NEXT_PUBLIC_FEATURE_WALLET_CREATOR=$NEXT_PUBLIC_FEATURE_WALLET_CREATOR \
    NEXT_PUBLIC_FEATURE_WALLET_OFFERS=$NEXT_PUBLIC_FEATURE_WALLET_OFFERS \
    NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:20-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 HOSTNAME=0.0.0.0 PORT=3000
COPY --from=builder --chown=node:node /app/public ./public
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
