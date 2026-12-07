# Optional sandbox image for future isolated runs.
# MVP prefers the target repo's own Dockerfile when present.
FROM python:3.11-slim
WORKDIR /work
COPY requirements.txt /tmp/requirements.txt
RUN pip install --no-cache-dir -r /tmp/requirements.txt || true
CMD ["python", "-c", "print('sciverify sandbox ready')"]
