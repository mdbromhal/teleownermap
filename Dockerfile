# Teleownermap: library, ingest/matching commands and the web app in one image.
# Use it through docker-compose.yml (see SETUP.md, "Run with Docker").
FROM python:3.12-slim

# FCC downloads use curl.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl \
    && rm -rf /var/lib/apt/lists/*

# Run as an ordinary user whose IDs match yours, so files in ./data are yours on Linux.
ARG UID=1000
ARG GID=1000
RUN (getent group "${GID}" >/dev/null || groupadd -g "${GID}" app) \
    && useradd -m -o -u "${UID}" -g "${GID}" app

WORKDIR /app
COPY pyproject.toml README.md LICENSE ./
COPY src ./src
COPY webapp ./webapp
COPY docker ./docker
# Editable install: the tool finds data/ next to its code, i.e. /app/data (mounted).
RUN pip install --no-cache-dir -e ".[web]" \
    && mkdir -p data results \
    && chown "${UID}:${GID}" data results

USER app
ENV PYTHONUNBUFFERED=1 \
    TELEOWNERMAP_HMAC_KEY_FILE=/secrets/hmac.key
EXPOSE 8770
CMD ["python", "webapp/app.py", "--host", "0.0.0.0", "--port", "8770"]
