FROM nginx:1.27-alpine AS runtime-base
COPY nginx.conf /etc/nginx/templates/default.conf.template
COPY docker-start.sh /usr/local/bin/docker-start.sh
RUN sed -i 's/\r$//' /usr/local/bin/docker-start.sh && chmod +x /usr/local/bin/docker-start.sh
EXPOSE 80
HEALTHCHECK --interval=10s --timeout=3s --retries=5 CMD wget -q -O /dev/null http://127.0.0.1/ || exit 1
CMD ["/usr/local/bin/docker-start.sh"]

FROM node:22-alpine AS builder
WORKDIR /app
ARG VITE_API_BASE_URL=/api/v1
ARG VITE_LOCAL_AUTO_AUTH=true
ENV VITE_API_BASE_URL=$VITE_API_BASE_URL
ENV VITE_LOCAL_AUTO_AUTH=$VITE_LOCAL_AUTO_AUTH
COPY package*.json ./
RUN npm ci --no-audit --no-fund
COPY . .
RUN npm run build

FROM runtime-base AS final
COPY --from=builder /app/dist /usr/share/nginx/html
