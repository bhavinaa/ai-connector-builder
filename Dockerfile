# One image for both the harness and the mock API (docker-compose.yml picks the command).
FROM python:3.11-slim

COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /app

# Install dependencies first so code changes don't invalidate this layer.
COPY pyproject.toml README.md ./
COPY src ./src
RUN uv pip install --system -e .

COPY . .

ENTRYPOINT ["connector-eval"]
CMD ["--help"]
