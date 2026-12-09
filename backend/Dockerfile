FROM python:3.15.0-slim-bookworm@sha256:0e019bbdfb5d9874cb2389f1c2884b64aa2ac97c99960b5bc521cef978c0617d

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    UV_PROJECT_ENVIRONMENT=/opt/venv \
    UV_COMPILE_BYTECODE=1 \
    PATH=/opt/venv/bin:$PATH

# uv itself, only as the files PyPI lists for 0.13.9 (x86-64 and ARM; never built from source).
COPY uv-requirements.txt /tmp/
RUN pip install --no-cache-dir --only-binary=:all: --require-hashes -r /tmp/uv-requirements.txt \
    && rm /tmp/uv-requirements.txt

WORKDIR /srv
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project
COPY alembic.ini ./
COPY app ./app

RUN useradd --system --uid 10001 --no-create-home app
USER app
EXPOSE 8000
# Web processes: uvicorn reads WEB_CONCURRENCY (default 1); set it per environment to scale (O10).
# Port from PORT when the host sets one (Render, render.yaml); 8000 otherwise.
CMD ["sh", "-c", "exec uvicorn app.main:create_app --factory --host 0.0.0.0 --port ${PORT:-8000} --proxy-headers"]
