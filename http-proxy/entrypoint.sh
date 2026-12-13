#!/bin/sh
set -eu

HTTP_BIND_ADDR="${HTTP_BIND_ADDR:-0.0.0.0}"
HTTP_BIND_PORT="${HTTP_BIND_PORT:-40001}"
HTTP_USER="${HTTP_USER:-}"
HTTP_PASS="${HTTP_PASS:-}"
REMOTE_SOCKS_ADDR="${REMOTE_SOCKS_ADDR:-microwarp:1080}"
REMOTE_SOCKS_USER="${REMOTE_SOCKS_USER:-}"
REMOTE_SOCKS_PASS="${REMOTE_SOCKS_PASS:-}"
VERBOSITY="${VERBOSITY:-info}"
ACL_FILE="${ACL_FILE:-}"

url_encode() {
    printf '%s' "$1" | od -An -tu1 -v | tr -s ' \t\n' '\n' | awk '
        /^[0-9]+$/ {
            b = $1 + 0
            if ((b >= 48 && b <= 57) || (b >= 65 && b <= 90) || (b >= 97 && b <= 122) || b == 45 || b == 46 || b == 95 || b == 126) {
                printf "%c", b
            } else {
                printf "%%%02X", b
            }
        }'
}

format_host() {
    case "$1" in
        \[*\]) printf '%s' "$1" ;;
        *:*)   printf '[%s]' "$1" ;;
        *)     printf '%s' "$1" ;;
    esac
}

# socks-hub requires a numeric IP:port for --remote-server (domain names fail
# with "domain address ... cannot be converted to SocketAddr"). Resolve Docker
# service hostnames like "microwarp:1080" via getent at startup.
resolve_host_port() {
    addr="$1"
    case "$addr" in
        \[*\]:*)
            host="${addr#\[}"
            host="${host%%\]:*}"
            port="${addr##*\]:}"
            printf '[%s]:%s' "$host" "$port"
            return 0
            ;;
    esac
    host="${addr%:*}"
    port="${addr##*:}"
    if [ "$host" = "$addr" ] || [ -z "$port" ]; then
        echo "错误：REMOTE_SOCKS_ADDR 格式应为 host:port，当前为: $addr" >&2
        return 1
    fi
    # Already an IPv4 literal?
    if printf '%s' "$host" | grep -Eq '^[0-9]+\.[0-9]+\.[0-9]+\.[0-9]+$'; then
        printf '%s:%s' "$host" "$port"
        return 0
    fi
    resolved=""
    for _ in 1 2 3 4 5; do
        resolved="$(getent ahostsv4 "$host" 2>/dev/null | awk 'NR==1 {print $1; exit}')"
        [ -n "$resolved" ] && break
        resolved="$(getent hosts "$host" 2>/dev/null | awk 'NR==1 {print $1; exit}')"
        [ -n "$resolved" ] && break
        sleep 1
    done
    if [ -z "$resolved" ]; then
        echo "错误：无法解析上游主机名 ${host}" >&2
        return 1
    fi
    printf '%s:%s' "$(format_host "$resolved")" "$port"
}

if [ -n "${LISTEN_PROXY_ROLE:-}" ]; then
    LISTEN_URL="$LISTEN_PROXY_ROLE"
    LISTEN_SAFE="(custom LISTEN_PROXY_ROLE)"
else
    if { [ -n "$HTTP_USER" ] && [ -z "$HTTP_PASS" ]; } || { [ -z "$HTTP_USER" ] && [ -n "$HTTP_PASS" ]; }; then
        echo "错误：HTTP_USER 与 HTTP_PASS 必须同时设置或同时留空。" >&2
        exit 1
    fi
    bind_host="$(format_host "$HTTP_BIND_ADDR")"
    if [ -n "$HTTP_USER" ]; then
        enc_u="$(url_encode "$HTTP_USER")"
        enc_p="$(url_encode "$HTTP_PASS")"
        LISTEN_URL="http://${enc_u}:${enc_p}@${bind_host}:${HTTP_BIND_PORT}"
        LISTEN_SAFE="http://***:***@${bind_host}:${HTTP_BIND_PORT}"
    else
        LISTEN_URL="http://${bind_host}:${HTTP_BIND_PORT}"
        LISTEN_SAFE="$LISTEN_URL"
    fi
fi

if [ -n "${REMOTE_SERVER:-}" ]; then
    REMOTE_URL="$REMOTE_SERVER"
    REMOTE_SAFE="(custom REMOTE_SERVER)"
else
    if { [ -n "$REMOTE_SOCKS_USER" ] && [ -z "$REMOTE_SOCKS_PASS" ]; } || { [ -z "$REMOTE_SOCKS_USER" ] && [ -n "$REMOTE_SOCKS_PASS" ]; }; then
        echo "错误：REMOTE_SOCKS_USER 与 REMOTE_SOCKS_PASS 必须同时设置或同时留空。" >&2
        exit 1
    fi
    resolved_remote="$(resolve_host_port "$REMOTE_SOCKS_ADDR")"
    if [ "$resolved_remote" != "$REMOTE_SOCKS_ADDR" ]; then
        echo "🔎 解析上游地址: ${REMOTE_SOCKS_ADDR} -> ${resolved_remote}"
    fi
    if [ -n "$REMOTE_SOCKS_USER" ]; then
        enc_ru="$(url_encode "$REMOTE_SOCKS_USER")"
        enc_rp="$(url_encode "$REMOTE_SOCKS_PASS")"
        REMOTE_URL="socks5://${enc_ru}:${enc_rp}@${resolved_remote}"
        REMOTE_SAFE="socks5://***:***@${resolved_remote}"
    else
        REMOTE_URL="socks5://${resolved_remote}"
        REMOTE_SAFE="$REMOTE_URL"
    fi
fi

echo "🚀 启动 socks-hub: listen=${LISTEN_SAFE} -> remote=${REMOTE_SAFE} (verbosity=${VERBOSITY})"

set -- /usr/local/bin/socks-hub \
    --listen-proxy-role "$LISTEN_URL" \
    --remote-server "$REMOTE_URL" \
    --verbosity "$VERBOSITY"

if [ -n "$ACL_FILE" ]; then
    set -- "$@" --acl-file "$ACL_FILE"
fi

exec "$@"
