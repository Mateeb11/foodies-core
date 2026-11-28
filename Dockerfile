# foodies-core is a library, not a service: this image runs its test suite in a clean environment.
#   docker build -t foodies-core-tests .
#   docker run --rm foodies-core-tests                       # unit tests (integration tests are skipped)
#   docker run --rm --env-file ../.env foodies-core-tests    # + integration tests against the hosted project
FROM python:3.12.12-slim-bookworm
COPY --from=ghcr.io/astral-sh/uv:0.9.26 /uv /usr/local/bin/uv
ENV UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=0 UV_NO_CACHE=1 UV_PROJECT_ENVIRONMENT=/opt/venv
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY pyproject.toml uv.lock README.md ./
RUN uv sync --frozen --no-install-project
COPY foodies_core ./foodies_core
COPY tests ./tests
RUN uv sync --frozen && chown -R app:app /app
USER app
CMD ["/opt/venv/bin/pytest", "-q", "-p", "no:cacheprovider"]
