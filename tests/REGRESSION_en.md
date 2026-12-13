# MicroWARP Regression Test Suite

[中文](REGRESSION.md) | **English** | [Back to README](../README_en.md) | [FAQ (FQA)](../FQA_en.md)

This document catalogs all regression test cases developed and verified for MicroWARP. Run the relevant sections after modifying `entrypoint.sh`, `Dockerfile`, `docker-compose.yml`, GitHub Actions workflows, or upgrading dependencies.

> **Isolation note**: When testing on a host running a production `microwarp` container, always use temporary container names (e.g. `mw-test-*`), temporary Docker volumes, and isolated ports, and remove them afterwards so production traffic and `/etc/wireguard` credentials remain untouched.

---

## 0. Matrix Overview

| ID | Area | Scope | Automation |
| :--- | :--- | :--- | :--- |
| `T01`–`T04` | Static & Config | Shell/Python syntax, Compose interpolation, dry-run mode | Local commands |
| `T05`–`T08` | Fail-Safe Auth | Refuse unauthenticated default, half-configured creds, quoted passwords, wrong creds | Local / Container |
| `T09`–`T13` | WireGuard Core Path | TCP/UDP IPv4, concurrent UDP, `0.0.0.0` multi-interface, dual-stack IPv6, leak negative controls | `tests/socks5_e2e.py` + CI |
| `T14`–`T16` | Persistence & Non-Destructive Toggle | `ENABLE_IPV6=0 -> 1` lossless round-trip, `:ro` mount, legacy IPv4 upgrade | Container tests |
| `T17`–`T18` | MASQUE (`usque`) Path | `socks` (TCP + concurrent UDP `bind`), `l4-socks` (shared volume + UDP reply code 7) | `tests/socks5_e2e.py` + CI |
| `T19`–`T20` | Healthcheck & Self-Healing | Adaptive `healthcheck` (`warp=on\|plus`), `EXIT_ON_NO_IP=1` fail-fast | Container tests |
| `T21`–`T22` | CI & GHCR Publishing | `deploy-test.yml` (all 3 paths), `docker-publish.yml` multi-arch + anonymous pull | GitHub Actions |
| `T23` | HTTP Proxy Sidecar | `socks-hub` `--profile http` opt-in startup, `warp=on\|plus` healthcheck, HTTP/HTTPS egress | Container tests |

---

## 1. Static & Configuration Checks

### `T01` Shell Syntax Check
```bash
sh -n entrypoint.sh
# Optional if installed:
shellcheck entrypoint.sh
```
- **Expected**: exit code `0`, no syntax errors.

### `T02` E2E Script Compilation & CLI Defaults
```bash
python3 -m py_compile tests/socks5_e2e.py
python3 tests/socks5_e2e.py --help
rm -rf tests/__pycache__
```
- **Expected**: default `host=127.0.0.1`, `port=40000`; exposes `--udp-mode`, `--udp-concurrency`, `--udp-client-addr`, `--ipv6-mode`, `--direct-ip`, `--direct-ipv6`.

### `T03` YAML Validation & Compose Interpolation
```bash
ruby -ryaml -e 'ARGV.each { |f| YAML.load_file(f); puts "OK: #{f}" }' \
  docker-compose.yml .github/workflows/deploy-test.yml .github/workflows/docker-publish.yml

docker compose config | grep -E '40000-40031|UDP_PUBLIC_ADDR'
UDP_PORT=40000-40063 docker compose config | grep -E '40000-40063'
docker compose config --services                     # microwarp only
docker compose --profile http config --services      # microwarp + socks-hub
docker compose --profile autoheal config --services  # microwarp + autoheal
```
- **Expected**: valid YAML; `UDP_PORT` expands identically in `ports` and `environment`; `autoheal` is excluded unless the profile is active.

### `T04` CI Dry-Run Mode (`MICROWARP_TEST_MODE=1`)
```bash
docker run --rm -e ALLOW_NO_AUTH=1 -e MICROWARP_TEST_MODE=1 microwarp-test:local
```
- **Expected**: skips all initialization and exits `0`.

---

## 2. Fail-Safe Authentication

### `T05` Refuse Unauthenticated Startup by Default (Negative Control)
```bash
docker run --rm microwarp-test:local
```
- **Expected**: fails fast with non-zero exit before registration or network I/O.

### `T06` Refuse Half-Configured Credentials (Negative Control)
```bash
docker run --rm -e SOCKS_USER=admin microwarp-test:local
docker run --rm -e SOCKS_PASS=secret microwarp-test:local
```
- **Expected**: both exit non-zero immediately.

### `T07` Explicit No-Auth Mode (`ALLOW_NO_AUTH=1`)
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
- **Expected**: `PASS` without credentials.

### `T08` Password Auth with Single Quotes & Rejection Controls
```bash
docker run -d --name mw-test-auth \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  -p 127.0.0.1:41081:1080 -p 127.0.0.1:41081-41084:41081-41084/udp \
  -e SOCKS_USER=admin -e "SOCKS_PASS=p@ss'word#1" -e UDP_PORT=41081-41084 \
  microwarp-test:local

python3 tests/socks5_e2e.py 127.0.0.1 41081 --user admin --password "p@ss'word#1" --udp-concurrency 2
! python3 tests/socks5_e2e.py 127.0.0.1 41081 --user admin --password wrong
! python3 tests/socks5_e2e.py 127.0.0.1 41081

docker rm -f mw-test-auth
```
- **Expected**: `yaml_sq` preserves single-quote password; valid credentials pass; wrong or missing credentials fail with exit `1`.

---

## 3. WireGuard Core Path (`hev-socks5-server`)

### `T09` Default Target E2E (`127.0.0.1 40000`)
```bash
python3 tests/socks5_e2e.py --direct-ip <HOST_PUBLIC_IPV4> --direct-ipv6 <HOST_PUBLIC_IPV6>
```
- **Expected**: TCP reports `warp=on|plus`, UDP egress is in the same `/16` pool and differs from `<HOST_PUBLIC_IPV4>`, and dual-stack deployments report IPv6 TCP + UDP `OK`.

### `T10` Concurrent `UDP ASSOCIATE` (`DST.PORT=0` + `UDP_PORT` Range)
```bash
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 6 --direct-ip <HOST_PUBLIC_IPV4>
```
- **Expected**: allocates distinct `relay_port` values within the configured UDP range and all 6 sessions pass.

### `T11` `UDP_PUBLIC_ADDR` Multi-Interface & Empty Override
```bash
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 2
python3 tests/socks5_e2e.py <TAILSCALE_OR_HOST_IP> 40000 --udp-concurrency 2
```
- **Expected**: default `0.0.0.0` / `::` works across both loopback and non-loopback interfaces; explicit `UDP_PUBLIC_ADDR=""` advertises container IP for same-network Docker clients.

### `T12` Mandatory Dual-Stack IPv6 (Including IPv4-Only Hosts)
```bash
python3 tests/socks5_e2e.py 127.0.0.1 40000 --udp-concurrency 4 --ipv6-mode required \
  --direct-ip <HOST_PUBLIC_IPV4> --direct-ipv6 <HOST_PUBLIC_IPV6>
./test_ip_warp.sh
curl -fsS --max-time 6 --socks5-hostname 127.0.0.1:40000 https://api6.ipify.org
```
- **Expected**: passes IPv6 TCP and IPv6 UDP even on IPv4-only hosts where `net.ipv6.conf.all.disable_ipv6=1`.

### `T13` Negative Leak & Mode Controls
```bash
WARP_IP="$(curl -4fsS --socks5-hostname 127.0.0.1:40000 https://1.1.1.1/cdn-cgi/trace | sed -n 's/^ip=//p')"
! python3 tests/socks5_e2e.py 127.0.0.1 40000 --direct-ip "$WARP_IP"

# Against an IPv4-only instance (ENABLE_IPV6=0):
python3 tests/socks5_e2e.py 127.0.0.1 <V4_ONLY_PORT> --ipv6-mode auto
! python3 tests/socks5_e2e.py 127.0.0.1 <V4_ONLY_PORT> --ipv6-mode required
```
- **Expected**: leak check and `--ipv6-mode required` both fail with exit `1` as expected.

---

## 4. Config Persistence & Lossless Toggle

### `T14` `ENABLE_IPV6=0 -> 1` Lossless Round-Trip
1. Start a fresh volume with `ENABLE_IPV6=0`: verify `wg0` has IPv4 only, `/tmp/wg0.conf` has mode `0600` and `AllowedIPs = 0.0.0.0/0`, while persisted `/etc/wireguard/wg0.conf` still retains its IPv6 `Address`. Record its `sha256`.
2. Restart with the same volume and `ENABLE_IPV6=1`: verify dual-stack IPv6 egress works without re-registering and `/etc/wireguard/wg0.conf` `sha256` is unchanged.

### `T15` Read-Only Mounted `wg0.conf:ro`
- Mount an existing `wg0.conf` with `:ro` and start with `ENABLE_IPV6=1`.
- **Expected**: boots cleanly via `/tmp/wg0.conf` with no read-only filesystem error and passes `warp=on|plus`.

### `T16` Legacy IPv4-Only `wg0.conf` Upgrade
- Follow backup and regeneration steps in [FQA_en.md](../FQA_en.md).
- **Expected**: backup created with `0600` permissions; regenerated config passes `python3 tests/socks5_e2e.py --udp-concurrency 4 --ipv6-mode required`.

---

## 5. MASQUE Path (`usque`)

### `T17` MASQUE `full socks` (TCP + Concurrent UDP `bind`)
```bash
CTR_IP="$(docker inspect -f '{{range .NetworkSettings.Networks}}{{.IPAddress}}{{end}}' mw-masque)"
python3 tests/socks5_e2e.py "$CTR_IP" 1080 --udp-concurrency 3 --udp-client-addr bind
```
- **Expected**: persists `/etc/wireguard/masque-config.json` and passes TCP + 3 concurrent UDP sessions.

### `T18` MASQUE `l4-socks` (Shared Volume + UDP Rejected)
```bash
python3 tests/socks5_e2e.py 127.0.0.1 41082 --udp-mode rejected
```
- **Expected**: reuses `masque-config.json` without re-registering; TCP passes via WARP and `UDP ASSOCIATE` returns SOCKS5 reply code `7`.

---

## 6. Healthcheck & Self-Healing

### `T19` Adaptive `healthcheck` & Tunnel-Loss Detection
- Verify `docker inspect --format '{{.State.Health.Status}}' microwarp` reaches `healthy` both with and without SOCKS auth and with custom `BIND_PORT`.
- Taking `wg0` down inside the container causes `warp=off` and transitions health to `unhealthy` (restarted automatically when `--profile autoheal` is enabled).

### `T20` `EXIT_ON_NO_IP=1` Startup Fail-Fast
```bash
docker run --rm \
  --cap-add NET_ADMIN --cap-add SYS_MODULE \
  --sysctl net.ipv4.conf.all.src_valid_mark=1 \
  -e ALLOW_NO_AUTH=1 -e EXIT_ON_NO_IP=1 -e ENDPOINT_IP=192.0.2.1:2408 \
  microwarp-test:local
```
- **Expected**: exits non-zero when synchronous egress probe fails, allowing Docker `restart: always` to retry.

---

## 7. GitHub Actions CI & GHCR Publishing

### `T21` `deploy-test.yml` Workflow
```bash
gh workflow run deploy-test.yml --repo Jonkimi/MicroWARP --ref main \
  -f run_wireguard=true -f run_masque=true
```
- **Expected**: WireGuard, MASQUE `socks`, and MASQUE `l4-socks` all pass with zero Node.js 20 deprecation warnings.

### `T22` `docker-publish.yml` Workflow & Anonymous Pull
```bash
gh workflow run docker-publish.yml --repo Jonkimi/MicroWARP --ref main

TOKEN="$(curl -fsSL 'https://ghcr.io/token?scope=repository:jonkimi/microwarp:pull' | python3 -c "import sys,json; print(json.load(sys.stdin)['token'])")"
curl -fsSI -H "Authorization: Bearer $TOKEN" \
  -H "Accept: application/vnd.oci.image.index.v1+json, application/vnd.docker.distribution.manifest.list.v2+json" \
  https://ghcr.io/v2/jonkimi/microwarp/manifests/latest
```
- **Expected**: multi-arch (`amd64` + `arm64`) indexes for both `microwarp` and `microwarp-http` publish cleanly with zero warnings and anonymous manifest fetches return `HTTP/2 200`.

---

## 8. HTTP Proxy Sidecar (`socks-hub`)

### `T23` Opt-In `--profile http` Startup & Healthcheck
```bash
docker compose --profile http up -d --build
docker inspect --format '{{.State.Health.Status}}' microwarp-http
curl -fsS --max-time 8 -x http://127.0.0.1:40001 https://1.1.1.1/cdn-cgi/trace | grep -E '^(ip|warp)='
curl -fsS --max-time 8 -x http://127.0.0.1:40001 https://api6.ipify.org
```
- **Expected**: `microwarp-http` binds `127.0.0.1:40001`, transitions to `healthy`, and routes HTTP/HTTPS requests through WARP.
