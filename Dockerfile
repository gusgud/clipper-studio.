# Builds the React frontend, then the Python backend that serves it (one container).
FROM node:22-slim AS web
WORKDIR /web
COPY frontend/package*.json ./
RUN npm install --no-audit --no-fund
COPY frontend ./
RUN npm run build

FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends \
      ffmpeg fonts-dejavu-core fontconfig ca-certificates \
    && rm -rf /var/lib/apt/lists/*
# Hugging Face Spaces runs containers as uid 1000
RUN useradd -m -u 1000 user
USER user
ENV HOME=/home/user PATH=/home/user/.local/bin:$PATH \
    DATA_DIR=/home/user/data PYTHONUNBUFFERED=1
WORKDIR /home/user/app
COPY --chown=user backend/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --chown=user backend/app ./app
COPY --chown=user --from=web /web/dist ./static
EXPOSE 7860
# One worker on purpose: the job queue and login rate limiter live in-process.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "7860", "--workers", "1"]
