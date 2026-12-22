FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24-2026.11.1

RUN apk add --no-cache jq
COPY --from=docker.io/tailscale/tailscale:v1.106.6 /usr/local/bin/tailscale /usr/local/bin/tailscaled /usr/local/bin/

COPY app /opt/email-gateway
RUN pip install --no-cache-dir /opt/email-gateway \
    && python3 -c "import sqlite3; sqlite3.connect(':memory:').execute('CREATE VIRTUAL TABLE t USING fts5(x)')"

COPY run.sh /run.sh
CMD ["/run.sh"]
