# **A web image** (a `07` §3.2 — a `node:22-alpine` build -> az
# `nginx:alpine` futtatás).
#
# **A build a KATALOGUST az API-bol tolti be** (a `05` §1: a
# `getStaticPaths` a build idoeben hivja az API-t) -> **a build
# argumentumai kozt a `SITE_URL`, az `API_BASE_URL` (a build oldali
# hivas) es a `PUBLIC_API_BASE_URL` (a bongeszo oldali, a JS-be beegetett)
# kotelezo.**
#
# **A `PUBLIC_API_BASE_URL` a build soran kerul a JS-be** -> **nem lehet
# utolag cserelni** -> **a deploy a megfelelo image-t valasztja.**

FROM node:22-alpine AS builder
WORKDIR /app
# **A `pnpm` a `packageManager` mezobol jon** (a `pnpm@10.33.0`) ->
# **a corepack az, aki ezt biztositja** -> **a `pnpm install --frozen-lockfile`
# a lockolt verziokat telepiti**.
RUN corepack enable
# **A workspace osszes package.json-e elobb kell** (a pnpm a lockfile
# alapjan a workspace tagokat oldja fel) -> **a forras masolasa UTAN**.
COPY package.json pnpm-lock.yaml pnpm-workspace.yaml ./
COPY apps/web/package.json apps/web/package.json
COPY packages/api-client/package.json packages/api-client/package.json
RUN pnpm install --frozen-lockfile
COPY apps/web ./apps/web
COPY packages/api-client ./packages/api-client

# **A build argumentumai** -> **az `ARG` a build-envbol jon, az `ENV` a
# build parancs kornyezete** (az Astro a process env-bol olvas).
ARG SITE_URL
ARG API_BASE_URL
ARG PUBLIC_API_BASE_URL
# **AZ ADAT VERZIÓJA** (a `DATA_VERSION`) -> **a statikus build a CÉL
# KÖRNYEZET DB-jéből olvas** (a `getStaticPaths` a build időben hívja az
# API-t) -> **a Docker cache a kódon és a build argumentumokon belül számít**
# -> **a DB változását a cache NEM látja** -> **a `pnpm build` rétege
# cache-elt marad** -> **a deploy a régi HTML-t szolgálja ki** (a napi
# betöltő eredménye nem jelenik meg a site-on) -> **a `DATA_VERSION` a
# cache-kulcs része** -> **az `ENV` változása invalidálja a build
# rétegét** -> **az adat változásakor a build újrafut**.
ARG DATA_VERSION
ENV SITE_URL=${SITE_URL} \
    API_BASE_URL=${API_BASE_URL} \
    PUBLIC_API_BASE_URL=${PUBLIC_API_BASE_URL} \
    DATA_VERSION=${DATA_VERSION}
RUN pnpm --filter @vessel-tracker/web build

FROM nginx:alpine
# **A statikus fajlok a `nginx`ben** (a `07` §3.3: az `output: 'static'`
# -> **a node adapter nem kell**) -> **a `dist/` a gyokor**.
COPY --from=builder /app/apps/web/dist /usr/share/nginx/html
# **A `nginx` konfiguracio** (a `try_files` a nyelvi-prefixes utvonalakhoz).
COPY infra/docker/nginx/default.conf /etc/nginx/conf.d/default.conf
# **A `nginx` a 80-as porton figyel** -> **a compose a `web` service-t
# a 80-as porton publikalja**.
EXPOSE 80
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["wget", "--quiet", "--tries=1", "--spider", "http://127.0.0.1/healthz"]
