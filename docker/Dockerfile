# SciVerify generic sandbox image.
# Used when the cloned target repo has no Dockerfile of its own.
# At runtime the reproduce runner mounts the clone at /work and runs a guessed entrypoint.
FROM python:3.11-slim

WORKDIR /work

ENV PIP_DISABLE_PIP_VERSION_CHECK=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

# Keep the image lean; project deps are installed from the mounted repo at run time.
CMD ["python", "-c", "print('sciverify sandbox ready')"]
