#!/bin/bash
set -euo pipefail
docker run --rm python:3.12-slim pip install --dry-run fastapi==0.115.6 2>&1 | tail -30
