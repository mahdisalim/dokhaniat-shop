ARG PYTHON_BASE_IMAGE=python:3.12-slim
FROM ${PYTHON_BASE_IMAGE}
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
# Offline overlay builds rely on PYTHON_BASE_IMAGE being preloaded with these
# runtime dependencies; this repository does not ship a vendor wheelhouse.
ARG PIP_NO_INDEX=0
# Offline installs are only supported when the supplied base image already contains
# every requirement. This Dockerfile does not provide a local wheelhouse.
RUN if [ "$PIP_NO_INDEX" = "1" ]; then \
      pip install --no-cache-dir --no-index -r requirements.txt; \
    else \
      pip install --no-cache-dir -r requirements.txt; \
    fi
COPY alembic.ini entrypoint.sh ./
COPY app ./app
COPY alembic ./alembic
USER root
RUN chmod +x /app/entrypoint.sh && useradd --create-home --uid 10001 appuser && chown -R appuser:appuser /app
USER appuser
EXPOSE 8000
ENTRYPOINT ["/app/entrypoint.sh"]
CMD ["serve"]
