FROM node:22.13.1-bookworm-slim AS build
WORKDIR /web
COPY package.json package-lock.json ./
RUN npm ci --registry=https://registry.npmjs.org
COPY index.html vite.config.js ./
COPY src ./src
RUN npm run build

FROM nginxinc/nginx-unprivileged:1.27.4-alpine
COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY --from=build /web/dist /usr/share/nginx/html
