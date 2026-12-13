# MicroWARP 常见问题与排错（FQA）

**中文** | [English](FQA_en.md) | [返回 README](README.md)

---

### 1. `python3 tests/socks5_e2e.py` 提示找不到 IPv6 / `IPv6 unavailable`

#### 常见现象

运行端到端测试脚本时 IPv4 通过，但 IPv6 提示不可用：

```text
TCP IPv4 egress ip=104.28.x.x warp=on
UDP IPv4[0] relay_port=40000 egress ip=104.28.x.x
TCP IPv6 unavailable (auto mode, continuing): SOCKS5 reply code 4
PASS: TCP (...) and 1 UDP session(s) (...) all egress via WARP; IPv6 unavailable
```

同时执行 `./test_ip_warp.sh`（宿主机有 IPv6 时）或 `curl` 访问 IPv6 地址可能出现：

```text
curl: (7) Can't complete SOCKS5 connection to 2600:1901:...:443. (4)
```

查看容器日志 `docker logs microwarp`，通常能看到：

```text
==> [MicroWARP] 检测到已有持久化配置，跳过注册
==> [MicroWARP] ⚠️  ENABLE_IPV6=1 但配置中无 IPv6 地址，仅启用 IPv4
```

#### 原因

1. **持久化卷里残留了旧版纯 IPv4 的 `wg0.conf`**：早期版本生成的 `/etc/wireguard/wg0.conf` 仅包含 `Address = 172.16.0.2/32` 和 `AllowedIPs = 0.0.0.0/0`，升级镜像后容器检测到已有配置文件会跳过注册，因此不会自动获得 IPv6 地址。
2. **镜像尚未重新构建或拉取**：若 `docker-compose.yml` 使用 `build: .`，直接 `docker compose up -d` 会复用本地旧镜像，需要加 `--build`（或改用预构建镜像 `docker compose pull && docker compose up -d`）。

#### 解决步骤：备份旧配置并重生成双栈 `wg0.conf`

先确认镜像已是最新（二选一）：

```bash
# 本地构建方式
docker compose up -d --build
# 或拉取 GHCR 预构建镜像
docker compose pull && docker compose up -d
```

然后备份旧配置、删除卷内旧 `wg0.conf` 并重启容器自动重新注册（**纯 `docker` 命令，不依赖 `docker compose` 插件版本**）：

```bash
# 1. 查询当前挂载到 /etc/wireguard 的 volume 名称
VOL_NAME="$(docker inspect microwarp --format '{{range .Mounts}}{{if eq .Destination "/etc/wireguard"}}{{.Name}}{{end}}{{end}}')"
echo "Volume: $VOL_NAME"

# 2. 备份旧的 wg0.conf 到当前目录（保留 600 权限）
BK="./.wg0.conf.ipv4-backup.$(date +%Y%m%d%H%M%S)"
docker cp microwarp:/etc/wireguard/wg0.conf "$BK"
chmod 600 "$BK"
echo "Backed up to $BK"

# 3. 停止容器，清除卷内旧 wg0.conf，然后重启以自动重新生成双栈配置
docker stop microwarp
docker run --rm --entrypoint rm -v "${VOL_NAME}:/etc/wireguard" "$(docker inspect microwarp --format '{{.Config.Image}}')" -f /etc/wireguard/wg0.conf
docker start microwarp
```

如果宿主机已安装 Docker Compose v2，第 3 步也可以简写为（默认卷名为 `microwarp_warp-data`）：

```bash
docker compose stop microwarp
docker run --rm --entrypoint rm -v microwarp_warp-data:/etc/wireguard "$(docker inspect microwarp --format '{{.Config.Image}}')" -f /etc/wireguard/wg0.conf
docker compose up -d microwarp
```

#### 验证双栈出口（IPv4 + IPv6，TCP + UDP）

等待容器启动完成（约 5–15 秒，可先用 `docker logs --tail 25 microwarp` 确认出现 `双栈地址` 和 `IPv6 ip=...`），然后运行：

```bash
# 强制校验 IPv4/IPv6 的 TCP 与 UDP 出口（默认目标 127.0.0.1 40000）
python3 tests/socks5_e2e.py --udp-concurrency 4 --ipv6-mode required
```

如需同时做防直连泄露对照，可附带宿主机公网 IP：

```bash
python3 tests/socks5_e2e.py --udp-concurrency 4 --ipv6-mode required \
  --direct-ip <宿主机公网IPv4> --direct-ipv6 <宿主机公网IPv6>
```

正常输出示例：

```text
TCP IPv4 egress ip=104.28.x.x warp=on
UDP IPv4[0] relay_port=40000 egress ip=104.28.x.x
...
TCP IPv6 egress ip=2a09:bac5:... warp=on
UDP IPv6[0] relay_port=40004 egress ip=2a09:bac5:...
PASS: TCP (...) and 4 UDP session(s) (...) all egress via WARP; IPv6 TCP (...) + UDP (...) OK
```

#### 如需回滚到旧配置

万一遇到 Cloudflare 注册限流，可将刚才备份的旧配置还原回去：

```bash
docker stop microwarp
docker cp "$BK" microwarp:/etc/wireguard/wg0.conf
docker start microwarp
```

---

### 2. 宿主机没有原生 IPv6（或 `disable_ipv6=1`），MicroWARP 还能出 IPv6 吗？

**可以。** MicroWARP 在独立的 Docker 容器网络命名空间里通过 `sysctls` 单独启用了 `net.ipv6.conf.all.disable_ipv6=0`，IPv6 流量封装在 WireGuard IPv4 隧道（`wg0`）内发出。即便宿主机是纯 IPv4 VPS，客户端通过 `127.0.0.1:40000` 依然可以正常代理访问 IPv6 目标（TCP 与 UDP 均支持）。

---

### 3. 临时设置 `ENABLE_IPV6=0` 会把持久化配置里的 IPv6 地址删掉吗？

**不会。** 当前版本每次启动时会将 `/etc/wireguard/wg0.conf` 复制为临时运行时配置 `/tmp/wg0.conf` 再执行改写并拉起 `wg-quick`，不会修改持久化文件，因此 `ENABLE_IPV6=0` 与 `ENABLE_IPV6=1` 之间可以无损切换，也支持只读挂载（`:ro`）自定义的 `wg0.conf`。

---

### 4. `tests/socks5_e2e.py` 的 `--direct-ip` / `--direct-ipv6` 是做什么的？

这两个参数均为可选，用于**防直连泄露负向校验**：
- TCP 探测目标为 Cloudflare `/cdn-cgi/trace`，本身带有 `warp=on|plus` 字段；
- UDP 探测目标为 OpenDNS `myip.opendns.com`，仅返回出口 IP。传入宿主机公网 IP 后，脚本会额外断言 TCP 与 UDP 的出口 IP 均不等于宿主机直连 IP，防止路由异常导致流量绕过隧道直连出去。
