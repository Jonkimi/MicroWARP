# MicroWARP 🚀

[![Docker Image](https://img.shields.io/badge/docker-ready-blue.svg)](https://github.com/Jonkimi/MicroWARP/packages)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> *Please strictly comply with the laws and regulations of your country and region. Any legal disputes or consequences arising from illegal use of this project have nothing to do with this project and its authors.*

[中文](README.md) | **English** | [FAQ / Troubleshooting (FQA)](FQA_en.md) | [Regression Tests](tests/REGRESSION_en.md)

A minimalist, high-performance Cloudflare WARP SOCKS5 (TCP + UDP) proxy in Docker.
Designed as a lightweight drop-in replacement for official `warp-cli` proxy images (e.g., `caomingjun/warp`).

### 📊 Performance Comparison

Here is a real-world performance test on a 1C1G (1 vCPU, 1GB RAM) VPS, comparing MicroWARP with the widely used `caomingjun/warp`.

| Metric | `caomingjun/warp` (Official Daemon) | 🚀 `MicroWARP` (Pure C + Kernel approach) | Improvement |
| :--- | :--- | :--- | :--- |
| **Image Size** | 201 MB | **~15–20 MB** *(includes optional usque)* | 📉 **~-90%** |
| **RAM Usage** | ~150 MB | **~1–5 MiB** *(WireGuard default; MASQUE userspace is higher)* | 📉 **-97%+** *(WG)* |
| **CPU Overhead** | High (Userspace App) | **~0.25%** (Kernel Space) | ⚡ **Near Zero** |
| **Core Engine** | Cloudflare `warp-cli` (Rust) | Linux `wg0` + `hev-socks5-server` (C, TCP + UDP) *(default)*<br>Optional **MASQUE** via `usque` | 🛠️ **Minimalist + Full SOCKS5** |
| **SOCKS5 Support** | TCP (Proxy mode) | **TCP CONNECT + UDP ASSOCIATE** | 📡 **Full TCP & UDP** |
| **IP Stack** | Mostly IPv4-focused | **Dual-stack IPv4 + IPv6** | 🌐 **Native** |
| **Tunnel Protocol** | WireGuard / MASQUE (daemon) | **WireGuard kernel (default)** or **MASQUE userspace** | 🔀 **Selectable** |

### 🌟 Why MicroWARP?

Many popular WARP Docker images rely on the official Cloudflare `warp-cli` daemon, which consumes **150MB+ RAM** and adds userspace overhead under concurrency.

**MicroWARP** takes a lighter approach:
1. **Kernel-Level WireGuard (default)**: Uses the native Linux `wg0` interface for near-zero CPU overhead and minimal memory usage.
2. **Full SOCKS5 (TCP + UDP ASSOCIATE)**: Uses [hev-socks5-server](https://github.com/heiher/hev-socks5-server) on the WireGuard path for both `CONNECT` (TCP) and `UDP ASSOCIATE` (UDP), with configurable UDP port ranges and automatic `0.0.0.0` relay address defaults for mainstream clients (Xray, Clash/mihomo, sing-box, etc.).
3. **Optional MASQUE**: Set `TUNNEL_PROTOCOL=masque` to use [usque](https://github.com/Diniboy1123/usque) (CONNECT-IP over HTTP/3 UDP 443, or HTTP/2 TCP 443 fallback) when WireGuard UDP is blocked or throttled.
4. **Native Dual-Stack**: Full **IPv4 + IPv6** WARP routing (`AllowedIPs = 0.0.0.0/0, ::/0`) with policy routing (table 128/129) for inbound reply paths.
5. **Self-Healing Ready**: Built-in `EXIT_ON_NO_IP` fail-fast startup probe, WARP-aware `healthcheck` (`warp=on|plus`), and opt-in `autoheal` profile.
6. **Seamless Tailscale Integration**: Restores return routes for IPv4 (`100.64.0.0/10`) and IPv6 (`fd7a:115c:a1e0::/48`) on the WireGuard path.
7. **Multi-Arch**: Native support for `amd64` and `arm64` (plus `armv7` registration path).

### 🎯 Use Cases

* **Proxy Upstream / Sidecar**: Use as a lightweight TCP+UDP WARP outbound for Xray, sing-box, Clash/mihomo, or Docker sidecars.
* **API Routing**: Route crawlers or AI API gateways through Cloudflare WARP egress IPs.
* **Outbound Privacy**: Hide your server's real egress IP behind WARP.
* **IPv6 Egress**: Reach IPv6-only destinations via WARP when the host lacks reliable native IPv6.

### 📦 Quick Start

Create a `docker-compose.yml` (or use the one included in this repository):

```yaml
services:
  microwarp:
    image: ghcr.io/jonkimi/microwarp:latest
    # Or build locally:
    # build: .
    container_name: microwarp
    restart: always
    ports:
      - "127.0.0.1:40000:1080"                                 # TCP
      - "127.0.0.1:${UDP_PORT:-40000-40031}:${UDP_PORT:-40000-40031}/udp" # UDP ASSOCIATE
    cap_add:
      - NET_ADMIN
      - SYS_MODULE
    sysctls:
      - net.ipv4.conf.all.src_valid_mark=1
      - net.ipv6.conf.all.disable_ipv6=0
      - net.ipv6.conf.default.disable_ipv6=0
      - net.ipv6.conf.all.forwarding=1
    environment:
      - UDP_PORT=${UDP_PORT:-40000-40031}
      - UDP_PUBLIC_ADDR=${UDP_PUBLIC_ADDR:-0.0.0.0}
      - SOCKS_USER=admin
      - SOCKS_PASS=change_me
      # Or for trusted loopback-only use without auth:
      # - ALLOW_NO_AUTH=1
      - EXIT_ON_NO_IP=1
    volumes:
      - warp-data:/etc/wireguard

volumes:
  warp-data:
```

Start the service:

```bash
docker compose up -d
```

> **Fail-safe authentication**: Starting without `SOCKS_USER` and `SOCKS_PASS` is refused unless you explicitly set `ALLOW_NO_AUTH=1`. If you enable `ALLOW_NO_AUTH=1`, bind published ports to `127.0.0.1` or restrict access via firewall.

### ⚙️ Environment Variables

| Variable | Default | Description |
| :--- | :--- | :--- |
| **`TUNNEL_PROTOCOL`** | `wireguard` | `wireguard` (kernel, default) or `masque` (usque). Aliases: `wg` / `usque`. |
| `BIND_ADDR` | `0.0.0.0` | SOCKS5 listen address. Use `::` for IPv6 / dual-stack listen. |
| `BIND_PORT` | `1080` | SOCKS5 TCP listen port inside the container. |
| `SOCKS_USER` / `SOCKS_PASS` | *(empty)* | Optional SOCKS5 authentication. Both must be set together; starting with neither set is refused unless `ALLOW_NO_AUTH=1`. |
| `ALLOW_NO_AUTH` | `0` | Fail-safe opt-in: `1` (or `true`/`yes`/`on`) allows starting without SOCKS credentials. |
| `UDP_PORT` | same as `BIND_PORT` (`40000-40031` in compose) | UDP ASSOCIATE relay port or port range `a-b` inside the container (WireGuard path; `0` = random). Each port serves 1 concurrent `UDP ASSOCIATE` (`DST.PORT=0`) per client IP; **publish the same port(s) on the host** (e.g. `40000-40031:40000-40031/udp`). |
| `UDP_PUBLIC_ADDR` | `0.0.0.0` / `::` | Address advertised in `UDP ASSOCIATE` replies. Defaults to `0.0.0.0` (IPv4) / `::` (IPv6) so mainstream clients (Xray, Clash, sing-box, etc.) automatically reuse the proxy IP they connected to. Set a specific host IP for clients that do not handle `0.0.0.0`, or `""` to advertise the container IP. |
| `SOCKS_WORKERS` | `2` | Worker threads for `hev-socks5-server` (WireGuard path). |
| `SOCKS_LOG_LEVEL` | `warn` | Log level for `hev-socks5-server` (`debug`, `info`, `warn`, `error`). |
| `EXIT_ON_NO_IP` | `0` | `1` = WireGuard path probes egress IPv4 synchronously at startup and exits non-zero if unreachable (Docker `restart` then retries). Default `0` probes in background and warns only. |
| `ENABLE_IPV6` | `1` | `1`/`true` = dual-stack WARP; `0` = IPv4-only. |
| `MTU` | `1280` | WireGuard interface MTU. |
| `KEEPALIVE` | `15` | `PersistentKeepalive` seconds (NAT/QoS keep-alive). |
| `ENDPOINT_IP` | *(wgcf default)* | Override **WireGuard** endpoint, e.g. `162.159.192.1:4500` or `[2606:4700:d0::a29f:c001]:4500`. |
| `GH_PROXY` | *(none)* | GitHub download proxy prefix for the `wgcf` binary. |
| `TAILSCALE_CIDR` | `100.64.0.0/10` | IPv4 mesh return-path CIDR restored after WireGuard up. |
| `TAILSCALE_CIDR_V6` | `fd7a:115c:a1e0::/48` | IPv6 mesh return-path CIDR restored after WireGuard up. |
| `MASQUE_PROXY_MODE` | `l4-socks` | `l4-socks` (TCP-only, lighter) or `socks` (full gVisor L3, TCP+UDP, heavier). |
| `MASQUE_HTTP2` | `0` | `1` = TCP/HTTP2 fallback when QUIC is blocked. Requires `MASQUE_PROXY_MODE=socks`. |
| `MASQUE_SNI` | *(empty)* | Optional SNI override (full `socks` only; ignored on `l4-socks`). |
| `MASQUE_MTU` | *(empty)* | Optional usque MTU (full `socks` only). |
| `GOMEMLIMIT` | `512MiB` | Soft cap for Go RSS on the MASQUE path (small VPS). |
| `WARP_JWT` | *(empty)* | Zero Trust team token for MASQUE `usque register`. |
| `WARP_LICENSE` | *(empty)* | Optional WARP+ license (best-effort apply via usque). |
| `USQUE_DEVICE_NAME` | `MicroWARP` | Device name sent during MASQUE registration. |
| `USQUE_CONFIG` | `/etc/wireguard/masque-config.json` | Persisted MASQUE identity (same volume as `wg0.conf`). |
| `MICROWARP_TEST_MODE` | `0` | `1` skips all init (CI / dry-run). |

### 📡 UDP ASSOCIATE Notes

* **Port range concurrency (`hev-socks5-server`)**: Under RFC 1928, clients like Xray open a `UDP ASSOCIATE` with `DST.PORT=0` per UDP flow. In `hev-socks5-server`, one fixed UDP port handles 1 concurrent `DST.PORT=0` association per client IP; a range of `N` ports handles `N` concurrent associations. The default `docker-compose.yml` publishes `40000-40031/udp` (32 concurrent sessions per client IP) and can be overridden via `.env` (e.g., `UDP_PORT=40000-40063`).
* **Zero-config relay IP**: `UDP_PUBLIC_ADDR` defaults to `0.0.0.0` / `::`. Mainstream clients (Xray, Clash/mihomo, sing-box, etc.) automatically replace `0.0.0.0` with the proxy address they connected to. Only clients that do not handle `0.0.0.0` need an explicit host IP.
* **Same Docker network (unlimited UDP concurrency)**: If your client (e.g., an Xray container) shares a Docker network with `microwarp`, connect directly to `microwarp:1080` with `UDP_PORT=0` and `UDP_PUBLIC_ADDR=""` — no UDP port publishing required.

### 🔀 WireGuard vs MASQUE

| | **WireGuard (default)** | **MASQUE (`usque`)** |
| :--- | :--- | :--- |
| Engine | Linux kernel `wg0` + `hev-socks5-server` | [usque](https://github.com/Diniboy1123/usque) userspace |
| Wire protocol | UDP 2408 / 4500 | HTTP/3 QUIC **UDP 443** (optional HTTP/2 **TCP 443**) |
| RAM | **~1–5 MB** | Tens–hundreds of MB (set `GOMEMLIMIT`) |
| UDP ASSOCIATE | Supported (`UDP_PORT` range + `UDP_PUBLIC_ADDR=0.0.0.0`) | `l4-socks`: TCP only (rejects UDP with code 7); `socks`: TCP+UDP on `BIND_PORT` (advertises container IP + strict `LimitUDP`) |
| Best for | 1C1G VPS, Xray/Clash sidecar, max efficiency | WireGuard blocked/throttled, "looks like HTTPS" |

> **Identity persistence:** both `wg0.conf` and `masque-config.json` live under `/etc/wireguard`. Always mount the volume — re-registering on every restart will hit Cloudflare rate limits.

### 🩺 Healthcheck & Self-Healing

| Stage | Failure | Recovery |
|---|---|---|
| Startup | Tunnel up but no egress IP | `EXIT_ON_NO_IP=1` → container exits → `restart: always` |
| Runtime | Tunnel drops while process stays alive | `healthcheck` (`warp=on\|plus`) marks `unhealthy` → **autoheal** restarts it |

`docker-compose.yml` includes a `healthcheck` that verifies `https://1.1.1.1/cdn-cgi/trace` returns `warp=on` or `warp=plus` (adapting automatically to `BIND_PORT` and `SOCKS_USER`/`SOCKS_PASS`), plus the `autoheal=true` label. The `autoheal` service is **opt-in** via a Compose profile:

```bash
docker compose --profile autoheal up -d      # enable runtime self-healing
# or put COMPOSE_PROFILES=autoheal in .env, then: docker compose up -d
docker compose up -d                         # default: autoheal not started
```

> `autoheal` mounts `/var/run/docker.sock` (full Docker control on the host). Skip it if another autoheal instance already watches `autoheal=true`.

### 🧪 End-to-End Verification

This repository includes a stdlib-only Python E2E script `tests/socks5_e2e.py` (default target: `127.0.0.1 40000`) verifying that TCP (`1.1.1.1/cdn-cgi/trace`, `warp=on|plus`), UDP (`myip.opendns.com` via `UDP ASSOCIATE`), and IPv6 TCP/UDP (`2606:4700:4700::1111` + `myip.opendns.com` AAAA, controllable via `--ipv6-mode auto|required|skip`) egress through Cloudflare WARP:

```bash
# Quick check using defaults (127.0.0.1 40000, auto IPv6 probe)
python3 tests/socks5_e2e.py

# WireGuard (TCP + 4 concurrent UDP + require IPv6 TCP/UDP)
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 4 --ipv6-mode required --direct-ip <HOST_PUBLIC_IP>

# With authentication
python3 tests/socks5_e2e.py --user admin --password change_me --udp-concurrency 4

# MASQUE full socks (via container IP with strict LimitUDP client binding)
python3 tests/socks5_e2e.py <CONTAINER_IP> 1080 --udp-concurrency 3 --udp-client-addr bind

# MASQUE l4-socks (TCP via WARP, UDP ASSOCIATE rejected with reply code 7)
python3 tests/socks5_e2e.py 127.0.0.1 1082 --udp-mode rejected
```

> See [tests/REGRESSION_en.md](tests/REGRESSION_en.md) for the full 22-case regression test matrix (auth fail-safe, lossless IPv6 toggle, MASQUE, self-healing, and CI checks).

### 🌐 IPv6 Notes

* **WARP tunnel dual-stack** is enabled by default (`ENABLE_IPV6=1`), retaining the IPv6 address from `wgcf` and setting `AllowedIPs = 0.0.0.0/0, ::/0`.
* **SOCKS listen**: default `BIND_ADDR=0.0.0.0` listens on IPv4. Set `BIND_ADDR=::` for IPv6 / dual-stack inbound connections.
* **Disable dual-stack** anytime with `ENABLE_IPV6=0` on hosts where IPv6 breaks `wg-quick` (non-destructive: persistent `wg0.conf` is never mutated).
* **Upgrading from an IPv4-only `wg0.conf` / `IPv6 unavailable`**: see [FQA_en.md](FQA_en.md) for backup and dual-stack regeneration steps.

### 🚀 Convert to HTTP Proxy (`socks-hub` Container)

The main `microwarp` image stays SOCKS5-only to remain minimal. For HTTP/HTTPS proxy access, this repository includes an opt-in [tun2proxy/socks-hub](https://github.com/tun2proxy/socks-hub) sidecar container (disabled by default):

```bash
# Start on demand (listens on 127.0.0.1:40001 -> upstream microwarp:1080)
docker compose --profile http up -d

# Or persist via .env (combinable with autoheal)
echo 'COMPOSE_PROFILES=http' >> .env
# echo 'COMPOSE_PROFILES=http,autoheal' >> .env
docker compose up -d
```

`docker-compose.yml` pulls the prebuilt multi-arch `ghcr.io/jonkimi/microwarp-http:latest` image by default (uncomment `build:` to build locally).

Verify health and HTTP egress through WARP:

```bash
# Container healthcheck verifies HTTP CONNECT -> socks-hub -> microwarp -> warp=on|plus
docker inspect --format '{{.State.Health.Status}}' microwarp-http

# Test HTTP proxy egress
curl -fsS -x http://127.0.0.1:40001 https://1.1.1.1/cdn-cgi/trace | grep -E '^(ip|warp)='
```

> Or run the `socks-hub` binary directly on the host:
> ```bash
> ./socks-hub --listen-proxy-role http://127.0.0.1:40001 --remote-server socks5://127.0.0.1:40000
> ```

---

### 🙏 Acknowledgements

* **[ccbkkb/MicroWARP](https://github.com/ccbkkb/MicroWARP)** — Original MicroWARP project on which this repository is based.
* [heiher/hev-socks5-server](https://github.com/heiher/hev-socks5-server) — Lightweight C SOCKS5 server (TCP + UDP ASSOCIATE).
* [ViRb3/wgcf](https://github.com/ViRb3/wgcf) — Unofficial CLI for Cloudflare WARP WireGuard registration.
* [Diniboy1123/usque](https://github.com/Diniboy1123/usque) — Open-source Cloudflare WARP MASQUE / CONNECT-IP client.
* [tun2proxy/socks-hub](https://github.com/tun2proxy/socks-hub) — Lightweight Rust HTTP-to-SOCKS5 proxy hub.
