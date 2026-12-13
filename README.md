# MicroWARP 🚀

[![Docker Image](https://img.shields.io/badge/docker-ready-blue.svg)](https://github.com/Jonkimi/MicroWARP/packages)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> *请严格遵守您所在国家和地区的法律法规。任何因违法违规使用本项目而引发的法律纠纷或后果，均与本项目及作者无关。*
>
> *Please strictly comply with the laws and regulations of your country and region. Any legal disputes or consequences arising from illegal use of this project have nothing to do with this project and its authors.*

[English](#english) | [中文说明](#chinese) | [FQA / 常见问题](FQA.md)

### 📊 Performance Comparison

Here is a real-world performance test on a 1C1G (1 vCPU, 1GB RAM) VPS, comparing MicroWARP with the widely used `caomingjun/warp`.

以下是在 1C1G 服务器上的真实运行数据对比：

| Metric (指标) | `caomingjun/warp` (Official Daemon) | 🚀 `MicroWARP` (Pure C + Kernel approach) | Improvement (提升) |
| :--- | :--- | :--- | :--- |
| **Image Size**<br>(Docker 镜像体积) | 201 MB | **~15–20 MB** *(含可选 usque)* | 📉 **~-90%** |
| **RAM Usage**<br>(日常内存占用) | ~150 MB | **~1–5 MiB** WG 默认<br>*(MASQUE 为用户态，更高)* | 📉 **-97%+** *(WG)* |
| **CPU Overhead**<br>(高并发 CPU 损耗) | High (Userspace App) | **~0.25%** (Kernel Space) | ⚡ **Near Zero** |
| **Core Engine**<br>(底层核心引擎) | Cloudflare `warp-cli` (Rust) | Linux `wg0` + `hev-socks5-server` (C, TCP + UDP) *(default)*<br>Optional **MASQUE** via `usque` | 🛠️ **Minimalist + Full SOCKS5** |
| **SOCKS5 Support**<br>(代理能力) | TCP (Proxy mode) | **TCP CONNECT + UDP ASSOCIATE** | 📡 **Full TCP & UDP** |
| **IP Stack**<br>(协议栈) | Mostly IPv4-focused | **Dual-stack IPv4 + IPv6** | 🌐 **Native** |
| **Tunnel Protocol**<br>(隧道协议) | WireGuard / MASQUE (daemon) | **WireGuard kernel (default)** or **MASQUE userspace** | 🔀 **Selectable** |

---

<a name="english"></a>
## 🇬🇧 English

A minimalist, high-performance Cloudflare WARP SOCKS5 (TCP + UDP) proxy in Docker.
Designed as a lightweight drop-in replacement for official `warp-cli` proxy images (e.g., `caomingjun/warp`).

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

### 🌐 IPv6 Notes

* **WARP tunnel dual-stack** is enabled by default (`ENABLE_IPV6=1`), retaining the IPv6 address from `wgcf` and setting `AllowedIPs = 0.0.0.0/0, ::/0`.
* **SOCKS listen**: default `BIND_ADDR=0.0.0.0` listens on IPv4. Set `BIND_ADDR=::` for IPv6 / dual-stack inbound connections.
* **Disable dual-stack** anytime with `ENABLE_IPV6=0` on hosts where IPv6 breaks `wg-quick` (non-destructive: persistent `wg0.conf` is never mutated).
* **Upgrading from an IPv4-only `wg0.conf` / `IPv6 unavailable`**: see [FQA.md](FQA.md#english) for backup and dual-stack regeneration steps.

### 🚀 Convert to HTTP Proxy

The image stays SOCKS5-only to remain tiny. Use `gost` (or similar) if you also need HTTP proxy access:

```bash
nohup gost -F=socks5://admin:123456@127.0.0.1:40000 -L=http://127.0.0.1:8081 > /dev/null 2>&1 &
```

*Use `socks5://` (not `socks5h://`) so the host resolves DNS and avoids startup resolve timeouts.*

---

<a name="chinese"></a>
## 🇨🇳 中文说明

一个极简、高性能的 Cloudflare WARP SOCKS5（TCP + UDP）Docker 代理。
致力于为服务器提供极低资源占用的 WARP 出口解耦方案，支持 **TCP CONNECT + UDP ASSOCIATE** 与 **IPv4 / IPv6 双栈**。

### 🌟 为什么选择 MicroWARP？

市面上大多数 WARP 镜像（例如 `caomingjun/warp`）依赖于 Cloudflare 官方的 `warp-cli` 守护进程，内存占用通常在 **150MB+**，且在高并发下存在用户态性能开销。

**MicroWARP** 采用了更轻量的底层架构：
1. **内核级 WireGuard（默认）**：采用 Linux 原生内核态 `wg0` 接口接管流量，CPU 损耗近乎为零，内存占用仅约 **1–5 MB**。
2. **完整 SOCKS5（TCP + UDP ASSOCIATE）**：WireGuard 路径使用纯 C 实现的 [hev-socks5-server](https://github.com/heiher/hev-socks5-server)，同时支持 TCP 与 UDP 转发，支持配置 UDP 端口段，且默认回复 `0.0.0.0` 让 Xray、Clash/mihomo、sing-box 等主流客户端开箱即用。
3. **可选 MASQUE**：`TUNNEL_PROTOCOL=masque` 时使用 [usque](https://github.com/Diniboy1123/usque)（HTTP/3 UDP 443，可选回退 HTTP/2 TCP 443），适合 WireGuard UDP 被 QoS 或封锁的环境。
4. **原生双栈**：WireGuard 路径完整保留 IPv6，`AllowedIPs` 含 `0.0.0.0/0` 与 `::/0`，并通过策略路由（table 128/129）修复入站回包路径。
5. **完善的自愈能力**：支持启动期出口探测快速失败（`EXIT_ON_NO_IP=1`）、校验 `warp=on|plus` 的健康检查，以及按需开启的 `autoheal` 运行中自愈。
6. **原生兼容 Tailscale**：WireGuard 路径自动恢复 IPv4（`100.64.0.0/10`）和 IPv6（`fd7a:115c:a1e0::/48`）回程路由。
7. **多架构支持**：原生支持 `amd64` 与 `arm64`（注册路径亦兼容 `armv7`）。

### 🎯 典型应用场景
**⚠️ 声明：本项目专为服务端 (Server-side) 设计，并非个人电脑本地代理软件。**

1. **代理前置 / Sidecar**：作为 Xray、sing-box、Clash/mihomo 或其他容器服务的轻量 TCP + UDP WARP 出口。
2. **API 网络路由**：为服务器上的爬虫或大模型 API 网关提供稳定的 Cloudflare 出口 IP。
3. **服务端出口隐私**：隐藏 VPS 真实出口 IP，降低溯源风险。
4. **IPv6 出口**：在宿主机缺少原生 IPv6 或对等质量不佳时，通过 WARP 访问仅 IPv6 目标。

### 📦 快速开始

新建 `docker-compose.yml`（或直接使用仓库根目录自带的 `docker-compose.yml`）：

```yaml
services:
  microwarp:
    image: ghcr.io/jonkimi/microwarp:latest
    # 或本地源码构建：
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
      # 若仅在受信任本机回环使用且不需要密码，可改用：
      # - ALLOW_NO_AUTH=1
      - EXIT_ON_NO_IP=1
    volumes:
      - warp-data:/etc/wireguard # 持久化保存账号凭证

volumes:
  warp-data:
```

启动容器：
```bash
docker compose up -d
```

> **防呆安全默认**：未配置 `SOCKS_USER`/`SOCKS_PASS` 时会拒绝启动，除非显式设置 `ALLOW_NO_AUTH=1`。开启无认证模式时，建议仅绑定 `127.0.0.1` 或用防火墙限制来源。

### ⚙️ 环境变量一览

| 变量 | 默认值 | 说明 |
| :--- | :--- | :--- |
| **`TUNNEL_PROTOCOL`** | `wireguard` | `wireguard`（内核，默认）或 `masque`（usque）。别名：`wg` / `usque` |
| `BIND_ADDR` | `0.0.0.0` | SOCKS5 监听地址；需要 IPv6 入站时设为 `::` |
| `BIND_PORT` | `1080` | 容器内 SOCKS5 TCP 监听端口 |
| `SOCKS_USER` / `SOCKS_PASS` | 空 | 可选认证；两者必须同时设置。均未设置时拒绝启动（除非设 `ALLOW_NO_AUTH=1`） |
| `ALLOW_NO_AUTH` | `0` | 防呆开关：`1` 显式允许以无认证模式启动 |
| `UDP_PORT` | 同 `BIND_PORT`（compose 默认 `40000-40031`） | UDP ASSOCIATE 中继端口或端口段 `a-b`（容器内，WireGuard 路径；`0` 为随机）。单个端口对同一客户端 IP 仅支持 1 个并发 `UDP ASSOCIATE`（`DST.PORT=0`），**宿主机必须发布相同端口/端口段**（compose 中可通过 `.env` 的 `UDP_PORT` 统一覆盖） |
| `UDP_PUBLIC_ADDR` | `0.0.0.0` / `::` | `UDP ASSOCIATE` 回复中通告的地址。默认 `0.0.0.0`（IPv4）/ `::`（IPv6），主流客户端（Xray、Clash、sing-box 等）会自动复用所连代理 IP；不兼容的客户端可改填宿主机 IP，设为空 `""` 则返回容器内网地址 |
| `SOCKS_WORKERS` | `2` | `hev-socks5-server` 工作线程数（WireGuard 路径） |
| `SOCKS_LOG_LEVEL` | `warn` | `hev-socks5-server` 日志级别（`debug` / `info` / `warn` / `error`） |
| `EXIT_ON_NO_IP` | `0` | `1` = WireGuard 路径启动时同步探测出口 IPv4，失败则非 0 退出（由 Docker `restart` 重试）。默认后台探测，仅告警 |
| `ENABLE_IPV6` | `1` | `1` 双栈 / `0` 仅 IPv4 |
| `MTU` | `1280` | WireGuard MTU |
| `KEEPALIVE` | `15` | UDP 心跳秒数，对抗 NAT/QoS |
| `ENDPOINT_IP` | wgcf 默认 | **仅 WireGuard** 自定义节点，如 `162.159.192.1:4500` |
| `GH_PROXY` | 无 | 加速 `wgcf` 二进制下载的 GitHub 代理前缀 |
| `TAILSCALE_CIDR` | `100.64.0.0/10` | IPv4 组网回程网段（WireGuard 路径） |
| `TAILSCALE_CIDR_V6` | `fd7a:115c:a1e0::/48` | IPv6 组网回程网段（WireGuard 路径） |
| `MASQUE_PROXY_MODE` | `l4-socks` | `l4-socks`（仅 TCP，更轻）或 `socks`（gVisor 全栈，支持 TCP+UDP，更重） |
| `MASQUE_HTTP2` | `0` | `1` = QUIC 不可用时走 TCP/HTTP2；需 `MASQUE_PROXY_MODE=socks` |
| `MASQUE_SNI` | 空 | 可选 SNI（仅 full `socks`；`l4-socks` 忽略） |
| `MASQUE_MTU` | 空 | 可选 usque MTU（仅 full `socks`） |
| `GOMEMLIMIT` | `512MiB` | MASQUE 路径限制 Go 进程 RSS（小内存 VPS） |
| `WARP_JWT` | 空 | Zero Trust team token（MASQUE 注册） |
| `WARP_LICENSE` | 空 | 可选 WARP+（尽力通过 usque 绑定） |
| `USQUE_DEVICE_NAME` | `MicroWARP` | MASQUE 注册设备名 |
| `USQUE_CONFIG` | `/etc/wireguard/masque-config.json` | MASQUE 身份持久化路径（与 wg 共用 volume） |
| `MICROWARP_TEST_MODE` | `0` | `1` 跳过初始化（CI） |

### 📡 UDP ASSOCIATE 使用说明

* **端口段与并发（`hev-socks5-server`）**：像 Xray 这类客户端发起 `UDP ASSOCIATE` 时 `DST.PORT` 填 `0`。`hev-socks5-server` 单个固定端口对同一客户端 IP 同时只服务 1 路会话，配置 `N` 个端口的端口段即可支持 `N` 路并发。默认 `docker-compose.yml` 映射 `40000-40031/udp`（每 IP 32 路并发），可通过 `.env` 设置 `UDP_PORT=40000-40063` 随时扩缩。
* **免填宿主机 IP**：`UDP_PUBLIC_ADDR` 默认为 `0.0.0.0` / `::`，主流客户端（Xray、Clash/mihomo、sing-box 等）收到后会自动替换为所连代理 IP，无需手动填写宿主机 IP；仅极少数不处理 `0.0.0.0` 的客户端需显式填入宿主机 IP。
* **同 Docker 网络免映射（无限并发）**：如果客户端（如 Xray 容器）与 `microwarp` 在同一个自定义 Docker 网络，可直接连 `microwarp:1080`，设置 `UDP_PORT=0`（随机端口）和 `UDP_PUBLIC_ADDR=""`，无需映射任何 UDP 端口。

### 🔀 WireGuard 与 MASQUE 怎么选

| | **WireGuard（默认）** | **MASQUE（`usque`）** |
| :--- | :--- | :--- |
| 引擎 | 内核 `wg0` + `hev-socks5-server` | [usque](https://github.com/Diniboy1123/usque) 用户态 |
| 流量特征 | UDP 2408 / 4500 | HTTP/3 **UDP 443**（可选 HTTP/2 **TCP 443**） |
| 内存 | **约 1–5 MB** | 数十～上百 MB（请设 `GOMEMLIMIT`） |
| UDP ASSOCIATE | 完整支持（`UDP_PORT` 端口段 + 默认 `0.0.0.0`） | `l4-socks` 仅 TCP（返回错误码 7）；`socks` 单端口复用（通告容器内网 IP 且开启严格 `LimitUDP`） |
| 适用场景 | 1C1G VPS、同机 Xray/Clash 前置、极致省资源 | WireGuard 被封/QoS、需要更像 HTTPS |

> **务必挂载 volume**：`wg0.conf` 与 `masque-config.json` 都在 `/etc/wireguard`。每次重启重新注册会触发 Cloudflare 限流。

### 🩺 健康检查与自愈机制

| 阶段 | 故障 | 恢复方式 |
|---|---|---|
| 启动时 | 隧道已建立但探测不到出口 IP | `EXIT_ON_NO_IP=1` → 容器退出 → `restart: always` 重启 |
| 运行中 | 隧道中途断开，进程仍存活 | `healthcheck` 校验 `warp=on\|plus` 标记 `unhealthy` → **autoheal** 重启 |

`docker-compose.yml` 内置 `healthcheck`（自动适配 `BIND_PORT` 与 `SOCKS_USER`/`SOCKS_PASS`）与 `autoheal=true` 标签（默认仅在 `docker ps` 显示状态，无副作用）。`autoheal` 服务通过 Compose profile **按需开启**：

```bash
docker compose --profile autoheal up -d      # 开启运行中自愈
# 或在 .env 写入 COMPOSE_PROFILES=autoheal，然后 docker compose up -d
docker compose up -d                         # 默认：不启动 autoheal
```

> `autoheal` 需挂载 `/var/run/docker.sock`，等同于授予宿主机 Docker 控制权。若机器上已有 autoheal 监听 `autoheal=true` 标签，无需重复启用。

### 🧪 端到端测试（E2E）

仓库内置纯 Python 标准库编写的 `tests/socks5_e2e.py`（默认目标 `127.0.0.1 40000`），用于校验 TCP（`1.1.1.1/cdn-cgi/trace` 返回 `warp=on|plus`）、UDP（经 `UDP ASSOCIATE` 查询 `myip.opendns.com`）以及 IPv6 TCP/UDP（`2606:4700:4700::1111` + `myip.opendns.com` AAAA，可通过 `--ipv6-mode auto|required|skip` 控制）均走 Cloudflare WARP 出口：

```bash
# 默认参数快速校验（127.0.0.1 40000，自动探测 IPv6）
python3 tests/socks5_e2e.py

# WireGuard 路径（TCP + 4 路并发 UDP + 强制校验 IPv6 出口）
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 4 --ipv6-mode required --direct-ip <宿主机公网IP>

# 带认证校验
python3 tests/socks5_e2e.py --user admin --password change_me --udp-concurrency 4

# MASQUE full socks（通过容器内网 IP + 绑定真实源端口）
python3 tests/socks5_e2e.py <容器IP> 1080 --udp-concurrency 3 --udp-client-addr bind

# MASQUE l4-socks（校验 TCP 走 WARP 且 UDP 返回错误码 7）
python3 tests/socks5_e2e.py 127.0.0.1 1082 --udp-mode rejected
```

### 🌐 IPv6 说明

* 默认开启双栈（`ENABLE_IPV6=1`），保留 wgcf 配置中的 IPv6 地址，并写入 `AllowedIPs = 0.0.0.0/0, ::/0`。
* 若要让 SOCKS 客户端通过 IPv6 连入，请设置 `BIND_ADDR=::`，并确保 Docker / 宿主机已启用 IPv6。
* 若宿主环境 IPv6 异常导致 `wg-quick` 失败，可设 `ENABLE_IPV6=0` 回退纯 IPv4（无损切换，不会改写持久化 `wg0.conf`）。
* 入站发布端口的回包路径会通过 IPv4 table 128 / IPv6 table 129 策略路由修复，避免非对称黑洞。
* 若 `tests/socks5_e2e.py` 提示 `IPv6 unavailable`（如旧版纯 IPv4 `wg0.conf` 升级而来），请参阅 [FQA.md](FQA.md#中文) 中的备份与重生成双栈配置命令。

### 🚀 扩展用法：转换为 HTTP 代理

基于 Unix 哲学，底层镜像未内置 HTTP 解析引擎以维持轻量化。如需 HTTP 代理，推荐使用 `gost` 进行本地转换：

```bash
nohup gost -F=socks5://admin:123456@127.0.0.1:40000 -L=http://127.0.0.1:8081 > /dev/null 2>&1 &
```

*注：请务必使用 `socks5://`（而非 `socks5h://`）以由宿主机处理 DNS 解析，避免启动时的解析超时问题。*

---

### 🙏 Acknowledgements / 致谢

* **[ccbkkb/MicroWARP](https://github.com/ccbkkb/MicroWARP)** — Original MicroWARP project on which this repository is based. / 本项目最初基于原版 MicroWARP 演进开发，衷心感谢原作者的开源架构与贡献。
* [heiher/hev-socks5-server](https://github.com/heiher/hev-socks5-server) — Lightweight C SOCKS5 server (TCP + UDP ASSOCIATE) / 轻量级纯 C SOCKS5 服务端（TCP + UDP）
* [ViRb3/wgcf](https://github.com/ViRb3/wgcf) — Unofficial CLI for Cloudflare WARP WireGuard registration / WireGuard 账号注册
* [Diniboy1123/usque](https://github.com/Diniboy1123/usque) — Open-source Cloudflare WARP MASQUE / CONNECT-IP client / 开源 WARP MASQUE 客户端
