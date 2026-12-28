FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24-2026.11.1 AS llama

RUN apk add --no-cache build-base cmake ninja git linux-headers
COPY scripts/build-llama-server.sh /tmp/build-llama-server.sh
# One CPU backend per ARM generation, chosen at startup: the runner's CPU is newer than a Pi's.
RUN GGML_VULKAN=OFF /tmp/build-llama-server.sh /opt/llama.cpp \
    -DGGML_NATIVE=OFF -DGGML_BACKEND_DL=ON -DGGML_CPU_ALL_VARIANTS=ON

FROM ghcr.io/home-assistant/base-python:3.14-alpine3.24-2026.11.1

RUN apk add --no-cache curl jq libstdc++ libgomp
COPY --from=llama /opt/llama.cpp/build/bin /opt/llama.cpp/build/bin
RUN ln -s /opt/llama.cpp/build/bin/llama-server /usr/local/bin/llama-server \
    && llama-server --version

COPY pyproject.toml /opt/email-gateway/
COPY src /opt/email-gateway/src
RUN pip install --no-cache-dir /opt/email-gateway

COPY email_gateway_sync/run.sh /run.sh
CMD ["/run.sh"]
