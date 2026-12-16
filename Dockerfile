FROM node:26-bookworm-slim AS console
WORKDIR /app
COPY web/package*.json web/
RUN cd web && npm ci --no-fund --no-audit
COPY THIRD_PARTY_NOTICES.txt .
COPY web/tsconfig.json web/build.mjs web/
COPY web/src web/src
COPY backend/railbind/seed.json backend/railbind/seed.json
RUN cd web && npm run build

FROM python:3.15-slim AS app
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /opt/railbind
COPY backend/requirements.lock .
RUN python -m pip install --no-cache-dir -r requirements.lock && python -m pip check
COPY backend/railbind ./backend/railbind
COPY --from=console /app/web/dist ./web/dist
USER 10001
EXPOSE 8080
CMD ["python","-m","uvicorn","railbind.main:app","--app-dir","backend","--host","0.0.0.0","--port","8080","--no-proxy-headers","--no-access-log"]
