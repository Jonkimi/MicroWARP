# MicroWARP 🚀

[![Docker Image](https://img.shields.io/badge/docker-ready-blue.svg)](https://github.com/Jonkimi/MicroWARP/packages)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)

> *请严格遵守您所在国家和地区的法律法规。任何因违法违规使用本项目而引发的法律纠纷或后果，均与本项目及作者无关。*

**中文** | [English](README_en.md) | [常见问题与排错 (FQA)](FQA.md) | [回归测试清单](tests/REGRESSION.md)

一个极简、高性能的 Cloudflare WARP SOCKS5（TCP + UDP）Docker 代理。
致力于为服务器提供极低资源占用的 WARP 出口解耦方案，支持 **TCP CONNECT + UDP ASSOCIATE** 与 **IPv4 / IPv6 双栈**。

### 📊 性能对比

以下是在 1C1G（1 vCPU, 1GB RAM）服务器上的真实运行数据对比（对比广泛使用的 `caomingjun/warp`）：

| 指标 | `caomingjun/warp`（官方守护进程） | 🚀 `MicroWARP`（纯 C + 内核方案） | 提升 |
| :--- | :--- | :--- | :--- |
| **Docker 镜像体积** | 201 MB | **~15–20 MB** *(含可选 usque)* | 📉 **~-90%** |
| **日常内存占用** | ~150 MB | **~1–5 MiB** *(WireGuard 默认；MASQUE 为用户态更高)* | 📉 **-97%+** *(WG)* |
| **高并发 CPU 损耗** | 较高（用户态守护进程） | **~0.25%**（内核态转发） | ⚡ **近乎零开销** |
| **底层核心引擎** | Cloudflare `warp-cli` (Rust) | Linux `wg0` + `hev-socks5-server` (C, TCP + UDP) *(默认)*<br>可选 **MASQUE**（`usque`） | 🛠️ **极简 + 完整 SOCKS5** |
| **SOCKS5 代理能力** | 仅 TCP（Proxy 模式） | **TCP CONNECT + UDP ASSOCIATE** | 📡 **完整 TCP & UDP** |
| **协议栈** | 偏重 IPv4 | **原生双栈 IPv4 + IPv6** | 🌐 **原生双栈** |
| **隧道协议** | WireGuard / MASQUE（守护进程） | **WireGuard 内核（默认）** 或 **MASQUE 用户态** | 🔀 **自由切换** |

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

> 完整开发与回归测试用例（含认证防呆、IPv6 无损切换、MASQUE、自愈、CI 校验等 22 项用例）见 [tests/REGRESSION.md](tests/REGRESSION.md)。

### 🌐 IPv6 说明

* 默认开启双栈（`ENABLE_IPV6=1`），保留 wgcf 配置中的 IPv6 地址，并写入 `AllowedIPs = 0.0.0.0/0, ::/0`。
* 若要让 SOCKS 客户端通过 IPv6 连入，请设置 `BIND_ADDR=::`，并确保 Docker / 宿主机已启用 IPv6。
* 若宿主环境 IPv6 异常导致 `wg-quick` 失败，可设 `ENABLE_IPV6=0` 回退纯 IPv4（无损切换，不会改写持久化 `wg0.conf`）。
* 入站发布端口的回包路径会通过 IPv4 table 128 / IPv6 table 129 策略路由修复，避免非对称黑洞。
* 若 `tests/socks5_e2e.py` 提示 `IPv6 unavailable`（如旧版纯 IPv4 `wg0.conf` 升级而来），请参阅 [FQA.md](FQA.md) 中的备份与重生成双栈配置命令。

### 🚀 扩展用法：转换为 HTTP 代理（`socks-hub` 容器）

基于 Unix 哲学，`microwarp` 主镜像仅保留 SOCKS5 以维持极简体积。如需 HTTP/HTTPS 代理，仓库已内置基于 [tun2proxy/socks-hub](https://github.com/tun2proxy/socks-hub) 的轻量 sidecar 容器（默认不随 `docker compose up -d` 自启，按需开启）：

```bash
# 按需启动 HTTP 代理（默认监听 127.0.0.1:40001 -> 上游 microwarp:1080）
docker compose --profile http up -d

# 或在 .env 中配置持久化启用（可与 autoheal 叠加）
echo 'COMPOSE_PROFILES=http' >> .env
# echo 'COMPOSE_PROFILES=http,autoheal' >> .env
docker compose up -d
```

如需直接使用预构建镜像，可在 `docker-compose.yml` 中将 `socks-hub` 服务的 `image:` 指向 `ghcr.io/jonkimi/microwarp-http:latest`。

验证 HTTP 代理出口与健康状态：

```bash
# 检查容器健康状态（内置 healthcheck 自动校验 HTTP -> WARP 的 warp=on|plus）
docker inspect --format '{{.State.Health.Status}}' microwarp-http

# 验证 IPv4 / IPv6 经 HTTP 代理走 WARP 出口
curl -fsS -x http://127.0.0.1:40001 https://1.1.1.1/cdn-cgi/trace | grep -E '^(ip|warp)='
```

> 如需单机不经容器直接运行 `socks-hub` 二进制：
> ```bash
> ./socks-hub --listen-proxy-role http://127.0.0.1:40001 --remote-server socks5://127.0.0.1:40000
> ```

---

### 🙏 致谢

* **[ccbkkb/MicroWARP](https://github.com/ccbkkb/MicroWARP)** — 本项目最初基于原版 MicroWARP 演进开发，衷心感谢原作者的开源架构与贡献。
* [heiher/hev-socks5-server](https://github.com/heiher/hev-socks5-server) — 轻量级纯 C SOCKS5 服务端（TCP + UDP）
* [ViRb3/wgcf](https://github.com/ViRb3/wgcf) — WireGuard 账号注册工具
* [Diniboy1123/usque](https://github.com/Diniboy1123/usque) — 开源 Cloudflare WARP MASQUE 客户端
* [tun2proxy/socks-hub](https://github.com/tun2proxy/socks-hub) — 轻量级 Rust HTTP ↔ SOCKS5 代理转换器
