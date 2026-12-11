FROM node:24-bookworm-slim AS vdk
WORKDIR /app/packages/vdk
COPY packages/vdk/package.json packages/vdk/index.mjs ./
COPY packages/vdk/bin/ ./bin/
RUN npm install --omit=dev --ignore-scripts --no-audit --no-fund

FROM python:3.12-slim-bookworm
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app/apps/api
COPY --from=vdk /usr/local/bin/node /usr/local/bin/node
COPY --from=vdk /app/packages/vdk /app/packages/vdk
COPY apps/api/requirements.txt ./
RUN apt-get update && apt-get install -y --no-install-recommends libstdc++6 libatomic1 \
    && rm -rf /var/lib/apt/lists/*
RUN pip install --no-cache-dir -r requirements.txt
COPY apps/api/src/ ./src/
USER 65532:65532
CMD ["python", "-m", "src.build_worker"]
