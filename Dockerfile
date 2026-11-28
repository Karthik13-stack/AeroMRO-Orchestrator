# One container serves the story page, the console, the API and the live WebSockets.
# PUBLIC DEMO WARNING: the API has no user login. All data is synthetic.

FROM node:20-slim AS web
WORKDIR /src
COPY frontend/package.json frontend/package-lock.json frontend/
RUN cd frontend && npm ci --no-audit --no-fund
COPY frontend frontend
COPY reference reference
RUN cd frontend && npm run build

FROM python:3.11-slim
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1 \
    PYTHONPATH=/app/backend HOST=0.0.0.0 PORT=8000 \
    FRONTEND_DIST=/app/frontend/dist WEIGHTS_DIR=/app/weights \
    DATABASE_URL=sqlite:////tmp/aeromro/app.db ERP_DATABASE_URL=sqlite:////tmp/aeromro/erp.db \
    CHECKPOINT_PATH=/tmp/aeromro/checkpoints.sqlite \
    SIM_FLIGHT_INTERVAL_S=1.0 REFINE_STEPS=0 MALLOC_ARENA_MAX=2
COPY backend/requirements.txt backend/requirements.txt
RUN pip install torch==2.15.0 --index-url https://download.pytorch.org/whl/cpu \
 && pip install -r backend/requirements.txt
COPY backend/app backend/app
COPY --from=web /src/frontend/dist frontend/dist
# train the digital twin once, at build time
RUN python -m app.cli init
EXPOSE 8000
CMD ["python", "-m", "app"]
