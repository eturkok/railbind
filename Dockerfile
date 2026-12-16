ARG RB_NODE_IMAGE=node:26-bookworm-slim
ARG RB_PYTHON_IMAGE=python:3.14-alpine
FROM ${RB_NODE_IMAGE} AS console
WORKDIR /app
COPY web/package*.json web/
RUN cd web && npm ci --no-fund --no-audit
COPY LICENSE NOTICE THIRD_PARTY_NOTICES.txt ./
COPY web/tsconfig.json web/build.mjs web/
COPY web/src web/src
COPY backend/railbind/seed.json backend/railbind/seed.json
RUN cd web && npm run build

# Keep the runtime small. No compiler, installer or build credentials are required at run time.
FROM ${RB_PYTHON_IMAGE} AS python-base
RUN apk upgrade --no-cache

FROM python-base AS packages
COPY backend/requirements.lock .
RUN python -m pip install --only-binary=:all: --no-cache-dir --prefix=/runtime -r requirements.lock

FROM python-base AS app
LABEL org.opencontainers.image.source="https://github.com/eturkok/railbind" \
      org.opencontainers.image.title="RailBind" \
      org.opencontainers.image.licenses="Apache-2.0" \
      org.opencontainers.image.version="0.10.0"
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/railbind
COPY --from=packages /runtime/ /usr/local/
RUN python -m pip check \
    && python -c "import fastapi, psycopg, sqlite3, uvicorn, pypdf" \
    && python -m pip uninstall -y pip \
    && rm -rf /usr/local/lib/python3.14/ensurepip
COPY LICENSE NOTICE THIRD_PARTY_NOTICES.txt ./
COPY backend/railbind ./backend/railbind
COPY --from=console /app/web/dist ./web/dist
USER 10001
EXPOSE 8080
CMD ["python","-m","uvicorn","railbind.main:app","--app-dir","backend","--host","0.0.0.0","--port","8080","--no-proxy-headers","--no-access-log"]
