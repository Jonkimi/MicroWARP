#!/bin/sh
set -eu

port="${HTTP_BIND_PORT:-40001}"
proxy="http://127.0.0.1:${port}"

if [ -n "${HTTP_USER:-}" ] && [ -n "${HTTP_PASS:-}" ]; then
    curl -fsS --connect-timeout 5 -x "$proxy" -U "${HTTP_USER}:${HTTP_PASS}" https://1.1.1.1/cdn-cgi/trace \
        | grep -Eq '^warp=(on|plus)'
else
    curl -fsS --connect-timeout 5 -x "$proxy" https://1.1.1.1/cdn-cgi/trace \
        | grep -Eq '^warp=(on|plus)'
fi
