#!/usr/bin/env python3
"""SOCKS5 end-to-end check: TCP and UDP must both egress through WARP.

Usage:
    socks5_e2e.py HOST PORT [--user U --password P] [--direct-ip IP]

What it does (stdlib only):
  1. TCP  : SOCKS5 CONNECT (IPv4 1.1.1.1:443, TLS) -> /cdn-cgi/trace
            asserts warp=on|plus, records ip=<tcp_ip>
  2. UDP  : SOCKS5 UDP ASSOCIATE -> DNS A myip.opendns.com @208.67.222.222
            (OpenDNS answers with the querier's source IP) -> <udp_ip>
  3. asserts the UDP egress IP is in the same /16 as the TCP egress IP (whose
     warp=on is vouched for by Cloudflare itself) and, if given, that neither
     equals the host's direct IP. They are NOT required to be identical: WARP
     egresses from an address pool, so flows may get different IPs.

Exit code 0 = pass, 1 = fail.
"""
import argparse
import ipaddress
import socket
import ssl
import struct
import sys

TIMEOUT = 10


def same_pool(a, b, prefix=16):
    """WARP egresses from an address pool; flows may get different IPs in it."""
    net = ipaddress.ip_network("%s/%d" % (a, prefix), strict=False)
    return ipaddress.ip_address(b) in net


def recv_exact(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise RuntimeError("connection closed early")
        buf += chunk
    return buf


def handshake(sock, user, password):
    if user is not None:
        sock.sendall(b"\x05\x01\x02")
        if recv_exact(sock, 2) != b"\x05\x02":
            raise RuntimeError("server did not select user/pass auth")
        u, p = user.encode(), password.encode()
        sock.sendall(b"\x01" + bytes([len(u)]) + u + bytes([len(p)]) + p)
        if recv_exact(sock, 2) != b"\x01\x00":
            raise RuntimeError("authentication rejected")
    else:
        sock.sendall(b"\x05\x01\x00")
        if recv_exact(sock, 2) != b"\x05\x00":
            raise RuntimeError("server requires authentication")


def read_reply(sock):
    head = recv_exact(sock, 4)
    if head[1] != 0:
        raise RuntimeError("SOCKS5 reply code %d" % head[1])
    atyp = head[3]
    if atyp == 1:
        addr = socket.inet_ntoa(recv_exact(sock, 4))
    elif atyp == 4:
        addr = socket.inet_ntop(socket.AF_INET6, recv_exact(sock, 16))
    else:
        raise RuntimeError("unexpected ATYP %d" % atyp)
    port = struct.unpack(">H", recv_exact(sock, 2))[0]
    return addr, port


def tcp_egress(host, port, user, password):
    s = socket.create_connection((host, port), timeout=TIMEOUT)
    handshake(s, user, password)
    # IPv4 literal on purpose: a domain may resolve to IPv6 (dual-stack WARP),
    # and the UDP probe below is IPv4, so both must be compared in one family.
    s.sendall(b"\x05\x01\x00\x01" + socket.inet_aton("1.1.1.1") + struct.pack(">H", 443))
    read_reply(s)
    s = ssl.create_default_context().wrap_socket(s, server_hostname="1.1.1.1")
    s.sendall(b"GET /cdn-cgi/trace HTTP/1.0\r\nHost: 1.1.1.1\r\n\r\n")
    data = b""
    while True:
        try:
            chunk = s.recv(4096)
        except ssl.SSLError:
            break
        if not chunk:
            break
        data += chunk
    s.close()
    fields = dict(
        line.split("=", 1)
        for line in data.decode(errors="replace").splitlines()
        if "=" in line
    )
    if "ip" not in fields:
        raise RuntimeError("no trace in response: %r" % data[:200])
    return fields.get("ip"), fields.get("warp")


def udp_egress_concurrent(host, port, user, password, concurrency=1):
    """Hold `concurrency` simultaneous UDP ASSOCIATE control sockets open and query each."""
    qname = b"".join(
        bytes([len(p)]) + p.encode() for p in "myip.opendns.com".split(".")
    ) + b"\x00"

    sessions = []
    results = []
    try:
        for idx in range(concurrency):
            ctl = socket.create_connection((host, port), timeout=TIMEOUT)
            sessions.append(ctl)
            handshake(ctl, user, password)
            ctl.sendall(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
            relay_host, relay_port = read_reply(ctl)
            # An unspecified relay address means "same host as the TCP connection".
            if relay_host in ("0.0.0.0", "::"):
                relay_host = host

            tid = struct.pack(">H", 0xBEEF + idx)
            query = tid + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + qname + b"\x00\x01\x00\x01"
            pkt = b"\x00\x00\x00\x01" + socket.inet_aton("208.67.222.222") + struct.pack(">H", 53) + query

            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.settimeout(TIMEOUT)
            reply = None
            try:
                for _ in range(3):  # UDP: retry a couple of times
                    u.sendto(pkt, (relay_host, relay_port))
                    try:
                        reply, _ = u.recvfrom(4096)
                        break
                    except socket.timeout:
                        continue
            finally:
                u.close()
            if reply is None:
                raise RuntimeError("session %d: no UDP reply via relay %s:%d" % (idx, relay_host, relay_port))

            dns = reply[10:]  # strip SOCKS5 UDP header (RSV RSV FRAG ATYP IPv4 PORT)
            if dns[:2] != tid:
                raise RuntimeError("session %d: DNS transaction id mismatch" % idx)
            rcode = dns[3] & 0x0F
            ancount = struct.unpack(">H", dns[6:8])[0]
            if rcode != 0 or ancount < 1:
                raise RuntimeError("session %d: DNS rcode=%d answers=%d" % (idx, rcode, ancount))
            # Last answer record: RDATA is the final 4 bytes of an A record.
            results.append((relay_port, socket.inet_ntoa(dns[-4:])))
    finally:
        for ctl in sessions:
            try:
                ctl.close()
            except OSError:
                pass
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host")
    ap.add_argument("port", type=int)
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--direct-ip", help="host's own public IP; egress must differ")
    ap.add_argument(
        "--udp-concurrency",
        type=int,
        default=1,
        help="number of simultaneous UDP ASSOCIATE sessions to verify (default: 1)",
    )
    a = ap.parse_args()
    if a.udp_concurrency < 1:
        ap.error("--udp-concurrency must be >= 1")

    failures = []

    tcp_ip, warp = tcp_egress(a.host, a.port, a.user, a.password)
    print("TCP egress ip=%s warp=%s" % (tcp_ip, warp))
    if warp not in ("on", "plus"):
        failures.append("TCP: warp=%s (expected on|plus)" % warp)
    if a.direct_ip and tcp_ip == a.direct_ip:
        failures.append("TCP egress equals direct host IP (%s): not tunneled" % a.direct_ip)

    udp_results = udp_egress_concurrent(
        a.host, a.port, a.user, a.password, concurrency=a.udp_concurrency
    )
    for idx, (relay_port, udp_ip) in enumerate(udp_results):
        print("UDP[%d] relay_port=%d egress ip=%s" % (idx, relay_port, udp_ip))
        if not same_pool(tcp_ip, udp_ip):
            failures.append(
                "UDP[%d] egress %s is outside TCP egress pool %s/16" % (idx, udp_ip, tcp_ip)
            )
        if a.direct_ip and udp_ip == a.direct_ip:
            failures.append(
                "UDP[%d] egress equals direct host IP (%s): not tunneled" % (idx, a.direct_ip)
            )

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1
    udp_ips = ",".join(ip for _, ip in udp_results)
    print("PASS: TCP (%s) and %d UDP session(s) (%s) all egress via WARP" % (tcp_ip, len(udp_results), udp_ips))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print("FAIL:", e)
        sys.exit(1)
