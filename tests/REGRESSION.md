# MicroWARP 回归测试用例清单

**中文** | [English](REGRESSION_en.md) | [返回 README](../README.md) | [常见问题 (FQA)](../FQA.md)

本文档汇总 MicroWARP 开发与演进过程中覆盖的全部核心回归测试用例，便于后续修改 `entrypoint.sh`、`Dockerfile`、`docker-compose.yml`、CI workflow 或升级依赖组件后按项回归验证。

> **建议隔离测试**：在已有生产 `microwarp` 容器的宿主机上做回归时，请使用临时容器名（如 `mw-test-*`）、临时 volume 与临时端口，测试完毕后清理，避免影响线上容器与 `/etc/wireguard` 持久化凭证。

---

## 0. 快速回归总览

| 编号 | 分类 | 测试目标 | 自动化覆盖 |
| :--- | :--- | :--- | :--- |
| `T01`–`T04` | 静态与配置 | Shell/Python 语法、Compose 插值、CI 干跑模式 | 本地命令 |
| `T05`–`T08` | 认证与防呆 | 默认拒绝无认证、半配置拒绝、特殊字符密码、错密拒绝 | 本地 / 容器 |
| `T09`–`T13` | WireGuard 核心路径 | TCP/UDP IPv4、多路并发 UDP、`0.0.0.0` 跨网卡、IPv6 双栈、防泄露负向对照 | `tests/socks5_e2e.py` + CI |
| `T14`–`T16` | 配置持久化与无损切换 | `ENABLE_IPV6=0 -> 1` 无损往返、`:ro` 只读挂载、旧版 IPv4 配置升级 | 容器测试 |
| `T17`–`T18` | MASQUE (`usque`) 路径 | `socks`（TCP + 并发 UDP `bind`）、`l4-socks`（复用卷 + UDP 返回 code 7） | `tests/socks5_e2e.py` + CI |
| `T19`–`T20` | 健康检查与自愈 | `healthcheck` 自动适配认证/端口 + `warp=on\|plus`、`EXIT_ON_NO_IP=1` | 容器测试 |
| `T21`–`T22` | CI 与镜像发布 | `deploy-test.yml` 三路径全绿、`docker-publish.yml` 多架构与匿名拉取 | GitHub Actions |
| `T23` | HTTP 代理 sidecar | `socks-hub` `--profile http` 按需启动、健康检查 `warp=on\|plus`、HTTP/HTTPS 代理校验 | 容器测试 |

---

## 1. 静态与配置校验（无需网络）

### `T01` Shell 脚本语法检查
```bash
sh -n entrypoint.sh
# 若本机安装了 shellcheck：
shellcheck entrypoint.sh
```
- **预期**：退出码 `0`，无语法错误。

### `T02` E2E 脚本编译与默认参数检查
```bash
python3 -m py_compile tests/socks5_e2e.py
python3 tests/socks5_e2e.py --help
rm -rf tests/__pycache__
```
- **预期**：`host` 默认 `127.0.0.1`，`port` 默认 `40000`，包含 `--udp-mode`、`--udp-concurrency`、`--udp-client-addr`、`--ipv6-mode`、`--direct-ip`、`--direct-ipv6`。

### `T03` YAML 语法与 Compose 环境变量展开
```bash
ruby -ryaml -e 'ARGV.each { |f| YAML.load_file(f); puts "OK: #{f}" }' \
  docker-compose.yml .github/workflows/deploy-test.yml .github/workflows/docker-publish.yml

# 检查默认 UDP_PORT=40000-40031 展开
docker compose config | grep -E '40000-40031|UDP_PUBLIC_ADDR'
# 检查自定义端口段覆盖（两侧端口映射与环境变量须一致）
UDP_PORT=40000-40063 docker compose config | grep -E '40000-40063'
# 检查 http / autoheal 默认不启用、显式 profile 才启用
docker compose config --services                     # 仅输出 microwarp
docker compose --profile http config --services      # 输出 microwarp + socks-hub
docker compose --profile autoheal config --services  # 输出 microwarp + autoheal
```
- **预期**：YAML 全部解析成功；`UDP_PORT` 在 `ports` 与 `environment` 同步展开；`autoheal` 仅在指定 profile 时出现。

### `T04` CI 干跑模式 (`MICROWARP_TEST_MODE=1`)
```bash
docker run --rm -e ALLOW_NO_AUTH=1 -e MICROWARP_TEST_MODE=1 microwarp-test:local
```
- **预期**：打印跳过初始化日志并立即以退出码 `0` 退出。

---

## 2. 认证与安全防呆（Fail-Safe Auth）

### `T05` 未设密码且未设 `ALLOW_NO_AUTH=1`（反向用例）
```bash
docker run --rm microwarp-test:local
```
- **预期**：在注册/网络 I/O 之前立即拒绝启动，非 `0` 退出并提示需配置 `SOCKS_USER`/`SOCKS_PASS` 或显式设置 `ALLOW_NO_AUTH=1`。

### `T06` 仅设置用户名或仅设置密码（半配置反向用例）
```bash
docker run --rm -e SOCKS_USER=admin microwarp-test:local
docker run --rm -e SOCKS_PASS=secret microwarp-test:local
```
- **预期**：两者均立即拒绝启动，非 `0` 退出。

### `T07` 无认证模式（`ALLOW_NO_AUTH=1`）
```bash
docker run -d --name mw-test-noauth \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  --sysctl net.ipv6.conf.all.disable_ipv6=0 \
  --sysctl net.ipv6.conf.default.disable_ipv6=0 \
  --sysctl net.ipv6.conf.all.forwarding=1 \
  -p 127.0.0.1:41080:1080 -p 127.0.0.1:41080-41083:41080-41083/udp \
  -e ALLOW_NO_AUTH=1 -e UDP_PORT=41080-41083 \
  microwarp-test:local

python3 tests/socks5_e2e.py 127.0.0.1 41080 --udp-concurrency 4 --ipv6-mode required
docker rm -f mw-test-noauth
```
- **预期**：无凭据连接通过，`PASS`。

### `T08` 认证模式 + 特殊字符密码（含单引号）与错密拦截
```bash
docker run -d --name mw-test-auth \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  -p 127.0.0.1:41081:1080 -p 127.0.0.1:41081-41084:41081-41084/udp \
  -e SOCKS_USER=admin -e "SOCKS_PASS=p@ss'word#1" -e UDP_PORT=41081-41084 \
  microwarp-test:local

# 1. 正确凭据 -> 预期 PASS (exit 0)
python3 tests/socks5_e2e.py 127.0.0.1 41081 --user admin --password "p@ss'word#1" --udp-concurrency 2
# 2. 错误密码 -> 预期 FAIL (exit 1, authentication rejected)
! python3 tests/socks5_e2e.py 127.0.0.1 41081 --user admin --password wrong
# 3. 不带凭据 -> 预期 FAIL (exit 1, server requires authentication)
! python3 tests/socks5_e2e.py 127.0.0.1 41081

docker rm -f mw-test-auth
```
- **预期**：`yaml_sq` 正确转义含单引号密码，正确凭据通过，错误/空凭据被拒。

---

## 3. WireGuard 核心路径（`hev-socks5-server`）

### `T09` 默认目标快速 E2E（TCP + UDP IPv4 + 自动 IPv6）
```bash
# 默认连 127.0.0.1:40000
python3 tests/socks5_e2e.py --direct-ip <HOST_PUBLIC_IPV4> --direct-ipv6 <HOST_PUBLIC_IPV6>
```
- **预期**：TCP 返回 `warp=on|plus`，UDP 出口落在 TCP 同 `/16` 池且不等于 `<HOST_PUBLIC_IPV4>`；双栈环境同步输出 IPv6 TCP + UDP `OK`。

### `T10` 多路并发 `UDP ASSOCIATE`（`DST.PORT=0` + `UDP_PORT` 端口段）
```bash
# 校验 4~6 路同时打开的 UDP ASSOCIATE 会话（模拟 Xray 并发流）
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 6 --direct-ip <HOST_PUBLIC_IPV4>
```
- **预期**：每路会话分别获得端口段内不同 `relay_port`（如 `40000..40005`），全部经 WARP 出口并 `PASS`。

### `T11` `UDP_PUBLIC_ADDR` 跨接口与空值行为
1. **默认 `UDP_PUBLIC_ADDR=0.0.0.0`（或未设置）**：
   ```bash
   # 分别通过回环与非回环/Tailscale IP 验证，客户端应自动复用所连代理 IP
   python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 2
   python3 tests/socks5_e2e.py <TAILSCALE_OR_HOST_IP> 40000 --udp-concurrency 2
   ```
   - **预期**：两条均 `PASS`，无需为不同入口网卡改配宿主机 IP。
2. **显式 `UDP_PUBLIC_ADDR=""`（同 Docker 网络场景）**：
   - 检查日志输出 `UDP_PUBLIC_ADDR 为空：UDP ASSOCIATE 将回复容器内地址`，且同网段连接 `<CTR_IP>:1080` 可用。

### `T12` IPv6 双栈强制校验（含纯 IPv4 宿主机场景）
```bash
# 强制要求 IPv6 TCP (2606:4700:4700::1111) + IPv6 UDP (myip.opendns.com AAAA @2620:119:35::35)
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 4 --ipv6-mode required \
  --direct-ip <HOST_PUBLIC_IPV4> --direct-ipv6 <HOST_PUBLIC_IPV6>

# 顺带验证宿主机 curl + IPv6 域名
./test_ip_warp.sh
curl -fsS --max-time 6 --socks5-hostname 127.0.0.1:40000 https://api6.ipify.org
```
- **预期**：即使宿主机 `net.ipv6.conf.all.disable_ipv6=1`（无原生 IPv6），容器内通过 WARP 仍能稳定出 IPv6 TCP 与 IPv6 UDP。

### `T13` E2E 负向对照用例（验证脚本本身不会假绿）
```bash
# 1. 假定直连 IP 等于当前 WARP 出口 IP -> 必须判失败 (exit 1)
WARP_IP="$(curl -4fsS --socks5-hostname 127.0.0.1:40000 https://1.1.1.1/cdn-cgi/trace | sed -n 's/^ip=//p')"
! python3 tests/socks5_e2e.py 127.0.0.1 40000 --direct-ip "$WARP_IP"

# 2. 对纯 IPv4 实例（ENABLE_IPV6=0）：
#    - auto 模式：打印 IPv6 unavailable 并 exit 0
#    - required 模式：必须 FAIL 并 exit 1
python3 tests/socks5_e2e.py 127.0.0.1 <V4_ONLY_PORT> --ipv6-mode auto
! python3 tests/socks5_e2e.py 127.0.0.1 <V4_ONLY_PORT> --ipv6-mode required
```
- **预期**：所有负向对照均精准失败，避免静默误报。

---

## 4. 配置持久化与无损切换

### `T14` `ENABLE_IPV6=0 -> 1` 无损往返切换
```bash
VOL="mw-ipv6-toggle-vol"
docker volume create "$VOL"

# Phase 1: 首次 ENABLE_IPV6=0 启动
docker run -d --name mw-toggle \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  --sysctl net.ipv6.conf.all.disable_ipv6=0 \
  --sysctl net.ipv6.conf.default.disable_ipv6=0 \
  --sysctl net.ipv6.conf.all.forwarding=1 \
  -e ALLOW_NO_AUTH=1 -e ENABLE_IPV6=0 \
  -v "${VOL}:/etc/wireguard" microwarp-test:local

# 等待就绪后检查：
# 1) wg0 无全局 IPv6；/tmp/wg0.conf 权限 0600 且仅 0.0.0.0/0
# 2) /etc/wireguard/wg0.conf 仍包含 IPv6 Address，记录 sha256
docker exec mw-toggle sh -c 'ip -6 addr show dev wg0 scope global; ls -l /tmp/wg0.conf; grep Address /etc/wireguard/wg0.conf'
SHA1="$(docker exec mw-toggle sha256sum /etc/wireguard/wg0.conf | awk '{print $1}')"
docker rm -f mw-toggle

# Phase 2: 同 volume 切回 ENABLE_IPV6=1 重启
docker run -d --name mw-toggle \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  --sysctl net.ipv6.conf.all.disable_ipv6=0 \
  --sysctl net.ipv6.conf.default.disable_ipv6=0 \
  --sysctl net.ipv6.conf.all.forwarding=1 \
  -e ALLOW_NO_AUTH=1 -e ENABLE_IPV6=1 \
  -v "${VOL}:/etc/wireguard" microwarp-test:local

# 检查 IPv6 出口恢复，且持久化 wg0.conf sha256 不变
docker exec mw-toggle curl -fsS --max-time 6 --socks5-hostname 127.0.0.1:1080 https://api6.ipify.org
SHA2="$(docker exec mw-toggle sha256sum /etc/wireguard/wg0.conf | awk '{print $1}')"
test "$SHA1" = "$SHA2"

docker rm -f mw-toggle && docker volume rm "$VOL"
```
- **预期**：`wg0.conf` 原始内容全程无损，`SHA1 == SHA2`，切回 `ENABLE_IPV6=1` 无需重注册即恢复双栈。

### `T15` 只读挂载 `wg0.conf:ro`
```bash
docker run -d --name mw-ro \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  --sysctl net.ipv6.conf.all.disable_ipv6=0 \
  --sysctl net.ipv6.conf.default.disable_ipv6=0 \
  --sysctl net.ipv6.conf.all.forwarding=1 \
  -e ALLOW_NO_AUTH=1 -e ENABLE_IPV6=1 \
  -v /path/to/wg0.conf:/etc/wireguard/wg0.conf:ro \
  microwarp-test:local

docker exec mw-ro curl -4fsS --max-time 5 --socks5-hostname 127.0.0.1:1080 https://1.1.1.1/cdn-cgi/trace | grep -Eq '^warp=(on|plus)'
docker rm -f mw-ro
```
- **预期**：只读挂载不会触发 `Read-only file system` 报错，正常通过 `/tmp/wg0.conf` 启动。

### `T16` 旧版纯 IPv4 `wg0.conf` 升级备份与重生成
- 完整操作步骤与验证命令见 [FQA.md](../FQA.md)。
- **预期**：旧配置备份至 `.wg0.conf.ipv4-backup.*`（`0600`），重注册后 `python3 tests/socks5_e2e.py --udp-concurrency 4 --ipv6-mode required` 全通过。

---

## 5. MASQUE 路径（`usque`）

### `T17` MASQUE `full socks`（TCP + 并发 UDP `bind` + IPv6）
```bash
docker volume create mw-masque-vol
docker run -d --name mw-masque \
  --cap-add NET_ADMIN \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  --sysctl net.ipv6.conf.all.disable_ipv6=0 \
  --sysctl net.ipv6.conf.default.disable_ipv6=0 \
  --sysctl net.ipv6.conf.all.forwarding=1 \
  -v mw-masque-vol:/etc/wireguard \
  -e ALLOW_NO_AUTH=1 -e TUNNEL_PROTOCOL=masque -e MASQUE_PROXY_MODE=socks \
  -e ENABLE_IPV6=1 -e GOMEMLIMIT=512MiB \
  microwarp-test:local

# 等待 usque register 完成并监听 1080 后，经容器内网 IP 测试（usque 开启 LimitUDP）
CTR_IP="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' mw-masque)"
python3 tests/socks5_e2e.py "$CTR_IP" 1080 --udp-concurrency 3 --udp-client-addr bind
```
- **预期**：`/etc/wireguard/masque-config.json` 成功生成且非空；TCP 与 3 路并发 UDP 全部 `PASS`。

### `T18` MASQUE `l4-socks`（复用同一 volume + TCP-only 校验）
```bash
docker stop mw-masque
docker run -d --name mw-masque-l4 \
  --cap-add NET_ADMIN \
  -p 127.0.0.1:41082:1080 \
  -v mw-masque-vol:/etc/wireguard \
  -e ALLOW_NO_AUTH=1 -e TUNNEL_PROTOCOL=masque -e MASQUE_PROXY_MODE=l4-socks \
  -e GOMEMLIMIT=256MiB \
  microwarp-test:local

# 等待监听后校验：TCP 走 WARP，UDP ASSOCIATE 返回 reply code 7
python3 tests/socks5_e2e.py 127.0.0.1 41082 --udp-mode rejected

docker rm -f mw-masque mw-masque-l4 && docker volume rm mw-masque-vol
```
- **预期**：日志显示复用已有 `masque-config.json`（不重新注册）；TCP 走 WARP，UDP 返回 `reply code 7`，脚本 `PASS`。

---

## 6. 健康检查与自愈机制

### `T19` Compose `healthcheck` 自动适配与断线感知
- **无认证 / 有认证 / 自定义 `BIND_PORT`**：启动后 30s–90s 内 `docker inspect --format '{{.State.Health.Status}}' microwarp` 变为 `healthy`。
- **断线回落直连检测**：若容器内 `wg0` 被拉下（`ip link set wg0 down`），`1.1.1.1/cdn-cgi/trace` 返回 `warp=off`，健康检查失败并进入 `unhealthy`（如启用 `--profile autoheal`，由 `autoheal` 自动重启恢复）。

### `T20` `EXIT_ON_NO_IP=1` 启动期快速失败
```bash
docker run --rm \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  -e ALLOW_NO_AUTH=1 -e EXIT_ON_NO_IP=1 -e ENDPOINT_IP=192.0.2.1:2408 \
  microwarp-test:local
```
- **预期**：同步出口探测超时后立即以非 `0` 退出并打印 `EXIT_ON_NO_IP=1：无法获取出口 IP`（在 `restart: always` 下触发容器自动重启）。

---

## 7. GitHub Actions CI & GHCR 镜像发布回归

### `T21` 触发并验证 `deploy-test.yml`
```bash
gh workflow run deploy-test.yml --repo Jonkimi/MicroWARP --ref main \
  -f run_wireguard=true -f run_masque=true
gh run list --repo Jonkimi/MicroWARP --workflow deploy-test.yml --limit 3
```
- **预期**：WireGuard、MASQUE `socks`、MASQUE `l4-socks` 全部通过，且无 Node.js 20 弃用警告。

### `T22` 触发并验证 `docker-publish.yml` 与匿名拉取
```bash
gh workflow run docker-publish.yml --repo Jonkimi/MicroWARP --ref main

# 构建完成后校验匿名拉取 OCI multi-arch index 返回 HTTP 200
TOKEN="$(curl -fsSL 'https://ghcr.io/token?scope=repository:jonkimi/microwarp:pull' | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")"
curl -fsSI -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json" \
  https://ghcr.io/v2/jonkimi/microwarp/manifests/latest
```
- **预期**：`microwarp` 与 `microwarp-http` 的 `linux/amd64` + `linux/arm64` 构建推送成功，无 Node.js 20 弃用警告，匿名请求均返回 `HTTP/2 200`。

---

## 8. HTTP 代理 Sidecar（`socks-hub`）

### `T23` `--profile http` 按需启动与健康检查
```bash
# 默认不启 socks-hub；使用 --profile http 或 COMPOSE_PROFILES=http 启动
docker compose --profile http up -d --build

# 检查健康状态变为 healthy（内置 /usr/local/bin/healthcheck.sh 校验 warp=on|plus）
docker inspect --format '{{.State.Health.Status}}' microwarp-http

# 通过 HTTP 代理校验 IPv4 与 IPv6 出口均走 WARP
curl -fsS --max-time 8 -x http://127.0.0.1:40001 https://1.1.1.1/cdn-cgi/trace | grep -E '^(ip|warp)='
curl -fsS --max-time 8 -x http://127.0.0.1:40001 https://api6.ipify.org
```
- **预期**：`microwarp-http` 仅监听 `127.0.0.1:40001`，健康状态为 `healthy`，IPv4 返回 `warp=on|plus`，IPv6 返回 WARP 出口地址。
