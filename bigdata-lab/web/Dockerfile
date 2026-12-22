# 前端镜像：宿主机 `npx vite build` 产出 dist 后构建本镜像
# （构建顺序：npm install --registry=https://registry.npmmirror.com → npx vite build）
FROM nginx:1.28.0-alpine

COPY nginx.conf /etc/nginx/conf.d/default.conf
COPY dist /usr/share/nginx/html
