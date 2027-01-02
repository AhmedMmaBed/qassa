# Web container: React back-office at / and the Flutter customer PWA at /app/, API proxied to backend.
# Base images digest-pinned (R5); tags kept for Renovate/Dependabot digest bumps.
FROM node:22-alpine@sha256:83d923b3c7447fd998cbada9d918d67f64efc7375a104f4ce681f0e8cd496400 AS react
WORKDIR /src
COPY frontend/package*.json ./
RUN npm ci
COPY frontend/ ./
COPY VERSION scripts/ /tmp/v/
ARG SOURCE_COMMIT=""
RUN apk add --no-cache python3 && mkdir -p /scripts && cp /tmp/v/version.py /scripts/ && cp /tmp/v/VERSION / \
 && QASSA_VERSION=$(SOURCE_COMMIT=$SOURCE_COMMIT python3 /scripts/version.py) QASSA_CHANNEL=debug npm run build
# Public blog (docs/website/BLOG.md): plain HTML; the build stops on incomplete front matter. BLOG_DRAFTS=1 is for tests only.
COPY content/ /content/
ARG BLOG_DRAFTS=""
RUN BLOG_DRAFTS=$BLOG_DRAFTS npm run build:blog

FROM nginx:1.27-alpine@sha256:65645c7bb6a0661892a8b03b89d0743208a18dd2f3f17a54ef4b76fb8e2f2a10
COPY --from=react /src/dist /usr/share/nginx/html/admin
COPY --from=react /src/site-dist /usr/share/nginx/html/site
COPY --from=react /src/dist-blog /usr/share/nginx/html/blog-site
# Flutter PWA is prebuilt (deploy/build-pwa.sh): the host is ARM with a slow link.
COPY deploy/pwa /usr/share/nginx/html/pwa
COPY deploy/proxy.inc /etc/nginx/proxy.inc
# nginx's entrypoint renders templates with envsubst (PLATFORM_HOST) into conf.d/default.conf
COPY deploy/nginx.conf.template /etc/nginx/templates/default.conf.template
# a name nobody can own, until the shops' domain is set
ENV SHOP_DOMAIN=shops.invalid
RUN rm -f /etc/nginx/conf.d/default.conf
