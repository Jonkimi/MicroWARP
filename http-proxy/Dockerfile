# ==========================================
# Stage 1: Fetch prebuilt socks-hub binary (tun2proxy/socks-hub)
# ==========================================
FROM alpine:3.21 AS downloader

RUN apk add --no-cache curl ca-certificates unzip \
    && update-ca-certificates

ARG SOCKS_HUB_VERSION=0.2.12
ARG TARGETARCH

RUN set -eu; \
    case "${TARGETARCH}" in \
        amd64|x86_64) target=x86_64-unknown-linux-gnu ;; \
        arm64|aarch64) target=aarch64-unknown-linux-gnu ;; \
        arm|arm/v7) target=armv7-unknown-linux-gnueabihf ;; \
        *) echo "unsupported TARGETARCH=${TARGETARCH}" >&2; exit 1 ;; \
    esac; \
    url="https://github.com/tun2proxy/socks-hub/releases/download/v${SOCKS_HUB_VERSION}/socks-hub-${target}.zip"; \
    echo "Downloading ${url}"; \
    curl -fsSL -o /tmp/socks-hub.zip "${url}"; \
    unzip -q /tmp/socks-hub.zip -d /tmp/socks-hub-extract; \
    bin="$(find /tmp/socks-hub-extract -type f -name 'socks-hub' | head -n 1)"; \
    test -n "${bin}" && test -s "${bin}"; \
    install -m 755 "${bin}" /usr/local/bin/socks-hub

# ==========================================
# Stage 2: Minimal glibc runtime (compatible with amd64 & arm64 gnu builds)
# ==========================================
FROM debian:bookworm-slim

RUN apt-get update \
    && apt-get install -y --no-install-recommends curl ca-certificates \
    && rm -rf /var/lib/apt/lists/*

COPY --from=downloader /usr/local/bin/socks-hub /usr/local/bin/socks-hub
COPY entrypoint.sh /usr/local/bin/entrypoint.sh
COPY healthcheck.sh /usr/local/bin/healthcheck.sh

RUN chmod +x /usr/local/bin/entrypoint.sh /usr/local/bin/healthcheck.sh \
    && /usr/local/bin/socks-hub --version

EXPOSE 40001/tcp

HEALTHCHECK --interval=60s --timeout=10s --start-period=15s --retries=3 \
    CMD ["/usr/local/bin/healthcheck.sh"]

ENTRYPOINT ["/usr/local/bin/entrypoint.sh"]
