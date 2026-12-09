FROM node:24-alpine AS build

WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --legacy-peer-deps
COPY . .
RUN npm run build

FROM nginx:1.29-alpine AS runtime

RUN apk add --no-cache gettext \
    && rm -f /etc/nginx/conf.d/default.conf

COPY --from=build /app/dist /usr/share/nginx/html
COPY docker/nginx/default.conf /etc/nginx/conf.d/default.conf
COPY docker/nginx/nginx.conf /etc/nginx/nginx.conf
COPY docker/nginx/runtime-env.js.template /usr/share/nginx/html/runtime-env.js.template
COPY docker/nginx/entrypoint.sh /usr/local/bin/engos-entrypoint

RUN chmod 0755 /usr/local/bin/engos-entrypoint \
    && chown -R nginx:nginx /usr/share/nginx/html /var/cache/nginx /var/run /etc/nginx/conf.d

USER nginx:nginx
EXPOSE 8080
ENTRYPOINT ["/usr/local/bin/engos-entrypoint"]
CMD ["nginx", "-g", "daemon off;"]
