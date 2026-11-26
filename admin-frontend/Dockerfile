FROM node:20-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json* ./
RUN npm install --omit=dev=false

FROM node:20-alpine AS builder
WORKDIR /app
COPY --from=deps /app/node_modules ./node_modules
COPY . .
ARG NEXT_PUBLIC_API_BASE=/api
ARG PUBLIC_BASE_URL=http://admin.shop.local
ENV NEXT_PUBLIC_API_BASE=$NEXT_PUBLIC_API_BASE
# White-label branding, baked into the client bundle at build time (see src/lib/brand.ts).
ARG NEXT_PUBLIC_BRAND_NAME=
ARG NEXT_PUBLIC_BRAND_TAGLINE=
ARG NEXT_PUBLIC_BRAND_THEME=tobacco-lounge
ARG NEXT_PUBLIC_BRAND_KEY=mkt
ARG NEXT_PUBLIC_SHOP_URL=
ARG NEXT_PUBLIC_BRAND_LOGO=
ARG NEXT_PUBLIC_FEATURE_SMART_PLANNER=false
ARG NEXT_PUBLIC_FEATURE_PROJECTS=false
ARG NEXT_PUBLIC_FEATURE_CONSULT=true
ARG NEXT_PUBLIC_FEATURE_CONSULT_FAB=false
ENV NEXT_PUBLIC_BRAND_NAME=$NEXT_PUBLIC_BRAND_NAME NEXT_PUBLIC_BRAND_TAGLINE=$NEXT_PUBLIC_BRAND_TAGLINE \
    NEXT_PUBLIC_BRAND_THEME=$NEXT_PUBLIC_BRAND_THEME NEXT_PUBLIC_BRAND_KEY=$NEXT_PUBLIC_BRAND_KEY \
    NEXT_PUBLIC_SHOP_URL=$NEXT_PUBLIC_SHOP_URL NEXT_PUBLIC_BRAND_LOGO=$NEXT_PUBLIC_BRAND_LOGO \
    NEXT_PUBLIC_FEATURE_SMART_PLANNER=$NEXT_PUBLIC_FEATURE_SMART_PLANNER NEXT_PUBLIC_FEATURE_PROJECTS=$NEXT_PUBLIC_FEATURE_PROJECTS \
    NEXT_PUBLIC_FEATURE_CONSULT=$NEXT_PUBLIC_FEATURE_CONSULT NEXT_PUBLIC_FEATURE_CONSULT_FAB=$NEXT_PUBLIC_FEATURE_CONSULT_FAB
ENV PUBLIC_BASE_URL=$PUBLIC_BASE_URL
ENV NEXT_TELEMETRY_DISABLED=1
RUN npm run build

FROM node:20-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV NEXT_TELEMETRY_DISABLED=1
ENV HOSTNAME=0.0.0.0
ENV PORT=3000
RUN apk add --no-cache wget
# #28: only the standalone server, static assets and public/ ship; runs as the non-root "node" user.
# .next stays writable for the ISR/data cache (revalidate).
COPY --from=builder --chown=node:node /app/public ./public
COPY --from=builder --chown=node:node /app/.next/standalone ./
COPY --from=builder --chown=node:node /app/.next/static ./.next/static
USER node
EXPOSE 3000
CMD ["node", "server.js"]
