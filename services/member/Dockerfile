FROM node:20-alpine AS builder

WORKDIR /app

COPY package.json package-lock.json ./

RUN npm ci --omit=dev && \
    cp -R node_modules /install_node_modules

FROM node:20-alpine

LABEL maintainer="nekocafe-team"
LABEL service="member"
LABEL version="0.1.0"

RUN apk upgrade --no-cache && \
    addgroup -S appuser && \
    adduser -S -G appuser -h /app -s /sbin/nologin -D appuser

WORKDIR /app

COPY --from=builder /install_node_modules ./node_modules
COPY src ./src

RUN mkdir -p /app/logs && chown -R appuser:appuser /app

USER appuser

EXPOSE 8080

HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
  CMD ["node", "-e", "const http=require('http');http.get('http://localhost:8080/health',(r)=>process.exit(r.statusCode===200?0:1)).on('error',()=>process.exit(1));"]

CMD ["node", "src/index.js"]
