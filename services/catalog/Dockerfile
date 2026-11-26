FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
# #28: run as a fixed non-root uid (1000 = the host deploy user, so bind mounts stay writable)
RUN groupadd -g 1000 app && useradd -r -u 1000 -g app -d /app -s /usr/sbin/nologin app
WORKDIR /app
COPY requirements.txt .
COPY vendor ./vendor
RUN pip install --no-cache-dir --no-index --find-links=./vendor -r requirements.txt \
 && rm -rf ./vendor
COPY app ./app
COPY alembic.ini .
COPY alembic ./alembic
COPY content ./content
COPY entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh
RUN mkdir -p /data/media && chown app:app /data/media
USER app
ENV SITE_CONTENT_PATH=/app/content/site.yaml
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["serve"]
