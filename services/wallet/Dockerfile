ARG PYTHON_BASE_IMAGE=python:3.12-slim
FROM ${PYTHON_BASE_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
RUN groupadd -g 1000 app && useradd -r -u 1000 -g app -d /app -s /usr/sbin/nologin app
WORKDIR /app
COPY requirements.txt .
ARG PIP_NO_INDEX=0
RUN if [ "$PIP_NO_INDEX" = "1" ]; then \
      pip install --no-cache-dir --no-index -r requirements.txt; \
    else \
      pip install --no-cache-dir -r requirements.txt; \
    fi
COPY app ./app
COPY alembic.ini .
COPY alembic ./alembic
COPY scripts/migrate-ledger-to-wallet /usr/local/bin/migrate-ledger-to-wallet
COPY entrypoint.sh /entrypoint.sh
RUN chmod 755 /entrypoint.sh /usr/local/bin/migrate-ledger-to-wallet && chown -R app:app /app
USER app
EXPOSE 8000
ENTRYPOINT ["/entrypoint.sh"]
CMD ["serve"]
