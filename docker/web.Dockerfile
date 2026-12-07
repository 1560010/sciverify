# SciVerify browser UI (FastAPI + uvicorn).
# Build: docker build -f docker/web.Dockerfile -t sciverify-web .
# Run:   docker run --rm -p 8000:8000 sciverify-web
FROM python:3.11-slim

WORKDIR /app

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    SCIVERIFY_WEB_HOST=0.0.0.0 \
    SCIVERIFY_WEB_PORT=8000

COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY docker ./docker

RUN pip install --no-cache-dir .

EXPOSE 8000

CMD ["python", "-m", "sciverify.web"]
