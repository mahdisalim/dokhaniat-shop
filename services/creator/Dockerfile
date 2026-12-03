FROM python:3.12-slim
RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg && rm -rf /var/lib/apt/lists/*
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 1000 --create-home app
COPY . .
RUN mkdir -p /data/creator-media && chown app:app /data/creator-media
USER app
ENTRYPOINT ["sh", "/app/entrypoint.sh"]
CMD ["serve"]
