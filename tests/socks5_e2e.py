#!/usr/bin/env python3
"""SOCKS5 end-to-end check: verify TCP, UDP, and IPv6 egress through WARP.

Usage:
    socks5_e2e.py [HOST] [PORT] [--user U --password P] [--direct-ip IP]
                  [--direct-ipv6 IP6]
                  [--udp-mode required|rejected|skip]
                  [--udp-concurrency N]
                  [--udp-client-addr zero|bind]
                  [--ipv6-mode auto|required|skip]

Defaults:
    HOST = 127.0.0.1
    PORT = 40000

What it does (stdlib only):
  1. TCP IPv4 : SOCKS5 CONNECT (1.1.1.1:443, TLS) -> /cdn-cgi/trace
                asserts warp=on|plus, records ip=<tcp_ip>
  2. UDP IPv4 : depending on --udp-mode:
                - required (default): holds N simultaneous SOCKS5 UDP ASSOCIATE
                  sessions open, sends DNS A myip.opendns.com @208.67.222.222 on
                  each, and asserts every UDP egress IP is in the same /16 pool
                  as <tcp_ip> and differs from --direct-ip.
                - rejected: asserts UDP ASSOCIATE is rejected with SOCKS5 reply
                  code 7 (Command not supported), e.g. MASQUE usque l4-socks.
                - skip: skips UDP verification.
  3. IPv6     : depending on --ipv6-mode:
                - auto (default): probes IPv6 TCP (2606:4700:4700::1111:443 TLS
                  /cdn-cgi/trace, asserting warp=on|plus) and, when --udp-mode
                  is required, IPv6 UDP (DNS AAAA myip.opendns.com
                  @2620:119:35::35). Reports status without failing on IPv4-only
                  deployments, but fails if IPv6 connects without warp=on|plus
                  or leaks --direct-ipv6.
                - required: fails unless IPv6 TCP (and IPv6 UDP when --udp-mode
                  is required) succeeds via WARP.
                - skip: skips IPv6 verification.
  4. --udp-client-addr controls DST.ADDR/DST.PORT in UDP ASSOCIATE:
                - zero (default): sends 0.0.0.0:0 (as Xray/Clash/most clients do).
                - bind: binds the UDP socket on the TCP local IP first and sends
                  that exact IP:port (required by strict LimitUDP servers such as
                  usque socks / txthinking/socks5).

Exit code 0 = pass, 1 = fail.
"""
import argparse
import ipaddress
import socket
import ssl
import struct
import sys

TIMEOUT = 10


class Socks5ReplyError(RuntimeError):
    def __init__(self, code):
        super().__init__("SOCKS5 reply code %d" % code)
        self.code = code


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
        raise Socks5ReplyError(head[1])
    atyp = head[3]
    if atyp == 1:
        addr = socket.inet_ntoa(recv_exact(sock, 4))
    elif atyp == 4:
        addr = socket.inet_ntop(socket.AF_INET6, recv_exact(sock, 16))
    else:
        raise RuntimeError("unexpected ATYP %d" % atyp)
    port = struct.unpack(">H", recv_exact(sock, 2))[0]
    return addr, port


def _tcp_trace(host, port, user, password, target_ip, server_hostname):
    s = socket.create_connection((host, port), timeout=TIMEOUT)
    try:
        handshake(s, user, password)
        ip_obj = ipaddress.ip_address(target_ip)
        if ip_obj.version == 4:
            req = b"\x05\x01\x00\x01" + ip_obj.packed + struct.pack(">H", 443)
        else:
            req = b"\x05\x01\x00\x04" + ip_obj.packed + struct.pack(">H", 443)
        s.sendall(req)
        read_reply(s)
        s = ssl.create_default_context().wrap_socket(s, server_hostname=server_hostname)
        s.sendall(
            ("GET /cdn-cgi/trace HTTP/1.0\r\nHost: %s\r\n\r\n" % server_hostname).encode()
        )
        data = b""
        while True:
            try:
                chunk = s.recv(4096)
            except ssl.SSLError:
                break
            if not chunk:
                break
            data += chunk
    finally:
        try:
            s.close()
        except OSError:
            pass
    fields = dict(
        line.split("=", 1)
        for line in data.decode(errors="replace").splitlines()
        if "=" in line
    )
    if "ip" not in fields:
        raise RuntimeError("no trace in response: %r" % data[:200])
    return fields.get("ip"), fields.get("warp")


def tcp_egress(host, port, user, password):
    # IPv4 literal on purpose: a domain may resolve to IPv6 (dual-stack WARP),
    # and the IPv4 UDP probe below compares against this IPv4 pool.
    return _tcp_trace(host, port, user, password, "1.1.1.1", "1.1.1.1")


def tcp_egress_v6(host, port, user, password):
    return _tcp_trace(
        host, port, user, password, "2606:4700:4700::1111", "one.one.one.one"
    )


def unwrap_socks5_udp(reply):
    if len(reply) < 4:
        raise RuntimeError("truncated SOCKS5 UDP reply")
    atyp = reply[3]
    if atyp == 1:
        return reply[10:]
    if atyp == 4:
        return reply[22:]
    if atyp == 3:
        return reply[7 + reply[4]:]
    raise RuntimeError("unexpected UDP reply ATYP %d" % atyp)


def parse_dns_first_ip(dns, expected_tid, expected_qtype):
    if len(dns) < 12 or dns[:2] != expected_tid:
        raise RuntimeError("DNS transaction id mismatch")
    rcode = dns[3] & 0x0F
    qdcount, ancount = struct.unpack(">HH", dns[4:8])
    if rcode != 0 or ancount < 1:
        raise RuntimeError("DNS rcode=%d answers=%d" % (rcode, ancount))
    pos = 12
    for _ in range(qdcount):
        while pos < len(dns) and dns[pos] != 0:
            if dns[pos] & 0xC0 == 0xC0:
                pos += 2
                break
            pos += 1 + dns[pos]
        else:
            pos += 1
        pos += 4
    for _ in range(ancount):
        if pos >= len(dns):
            break
        if dns[pos] & 0xC0 == 0xC0:
            pos += 2
        else:
            while pos < len(dns) and dns[pos] != 0:
                pos += 1 + dns[pos]
            pos += 1
        rtype, _rclass, _ttl, rdlen = struct.unpack(">HHIH", dns[pos:pos + 10])
        pos += 10
        rdata = dns[pos:pos + rdlen]
        pos += rdlen
        if rtype == expected_qtype:
            if expected_qtype == 1 and rdlen == 4:
                return socket.inet_ntop(socket.AF_INET, rdata)
            if expected_qtype == 28 and rdlen == 16:
                return socket.inet_ntop(socket.AF_INET6, rdata)
    raise RuntimeError("DNS response contained no qtype=%d record" % expected_qtype)


def udp_expect_rejected(host, port, user, password):
    ctl = socket.create_connection((host, port), timeout=TIMEOUT)
    try:
        handshake(ctl, user, password)
        ctl.sendall(b"\x05\x03\x00\x01\x00\x00\x00\x00\x00\x00")
        try:
            relay_host, relay_port = read_reply(ctl)
        except Socks5ReplyError as e:
            return e.code
        raise RuntimeError(
            "expected UDP ASSOCIATE to be rejected, but got relay %s:%d"
            % (relay_host, relay_port)
        )
    finally:
        try:
            ctl.close()
        except OSError:
            pass


def udp_egress_concurrent(
    host,
    port,
    user,
    password,
    concurrency=1,
    client_addr_mode="zero",
    resolver_ip="208.67.222.222",
    qtype=1,
):
    """Hold `concurrency` simultaneous UDP ASSOCIATE control sockets open and query each."""
    qname = b"".join(
        bytes([len(p)]) + p.encode() for p in "myip.opendns.com".split(".")
    ) + b"\x00"
    resolver_obj = ipaddress.ip_address(resolver_ip)
    if resolver_obj.version == 4:
        dst_header = b"\x00\x00\x00\x01" + resolver_obj.packed + struct.pack(">H", 53)
    else:
        dst_header = b"\x00\x00\x00\x04" + resolver_obj.packed + struct.pack(">H", 53)

    sessions = []
    results = []
    try:
        for idx in range(concurrency):
            ctl = socket.create_connection((host, port), timeout=TIMEOUT)
            sessions.append(ctl)
            handshake(ctl, user, password)

            u = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            u.settimeout(TIMEOUT)
            try:
                if client_addr_mode == "bind":
                    local_ip = ctl.getsockname()[0]
                    u.bind((local_ip, 0))
                    uport = u.getsockname()[1]
                    req_addr = socket.inet_aton(local_ip) + struct.pack(">H", uport)
                else:
                    req_addr = b"\x00\x00\x00\x00\x00\x00"

                ctl.sendall(b"\x05\x03\x00\x01" + req_addr)
                relay_host, relay_port = read_reply(ctl)
                # An unspecified relay address means "same host as the TCP connection".
                if relay_host in ("0.0.0.0", "::"):
                    relay_host = host

                tid = struct.pack(">H", (0xBEEF + idx + qtype) & 0xFFFF)
                query = (
                    tid
                    + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
                    + qname
                    + struct.pack(">HH", qtype, 1)
                )
                pkt = dst_header + query

                reply = None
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
                raise RuntimeError(
                    "session %d: no UDP reply via relay %s:%d" % (idx, relay_host, relay_port)
                )

            dns = unwrap_socks5_udp(reply)
            egress_ip = parse_dns_first_ip(dns, tid, qtype)
            results.append((relay_port, egress_ip))
    finally:
        for ctl in sessions:
            try:
                ctl.close()
            except OSError:
                pass
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("host", nargs="?", default="127.0.0.1", help="SOCKS5 host (default: 127.0.0.1)")
    ap.add_argument("port", nargs="?", type=int, default=40000, help="SOCKS5 port (default: 40000)")
    ap.add_argument("--user")
    ap.add_argument("--password")
    ap.add_argument("--direct-ip", help="host's own public IPv4; egress must differ")
    ap.add_argument("--direct-ipv6", help="host's own public IPv6; egress must differ")
    ap.add_argument(
        "--udp-mode",
        choices=("required", "rejected", "skip"),
        default="required",
        help="UDP ASSOCIATE expectation (default: required)",
    )
    ap.add_argument(
        "--udp-concurrency",
        type=int,
        default=1,
        help="number of simultaneous UDP ASSOCIATE sessions to verify (default: 1)",
    )
    ap.add_argument(
        "--udp-client-addr",
        choices=("zero", "bind"),
        default="zero",
        help="client DST.ADDR/PORT sent in UDP ASSOCIATE (default: zero)",
    )
    ap.add_argument(
        "--ipv6-mode",
        choices=("auto", "required", "skip"),
        default="auto",
        help="IPv6 egress expectation: auto (report/warn), required (fail if unavailable), skip (default: auto)",
    )
    a = ap.parse_args()
    if a.udp_concurrency < 1:
        ap.error("--udp-concurrency must be >= 1")

    failures = []

    tcp_ip, warp = tcp_egress(a.host, a.port, a.user, a.password)
    print("TCP IPv4 egress ip=%s warp=%s" % (tcp_ip, warp))
    if warp not in ("on", "plus"):
        failures.append("TCP IPv4: warp=%s (expected on|plus)" % warp)
    if a.direct_ip and tcp_ip == a.direct_ip:
        failures.append("TCP IPv4 egress equals direct host IP (%s): not tunneled" % a.direct_ip)

    udp_results = []
    if a.udp_mode == "required":
        udp_results = udp_egress_concurrent(
            a.host,
            a.port,
            a.user,
            a.password,
            concurrency=a.udp_concurrency,
            client_addr_mode=a.udp_client_addr,
        )
        for idx, (relay_port, udp_ip) in enumerate(udp_results):
            print("UDP IPv4[%d] relay_port=%d egress ip=%s" % (idx, relay_port, udp_ip))
            if not same_pool(tcp_ip, udp_ip):
                failures.append(
                    "UDP IPv4[%d] egress %s is outside TCP egress pool %s/16" % (idx, udp_ip, tcp_ip)
                )
            if a.direct_ip and udp_ip == a.direct_ip:
                failures.append(
                    "UDP IPv4[%d] egress equals direct host IP (%s): not tunneled" % (idx, a.direct_ip)
                )
    elif a.udp_mode == "rejected":
        code = udp_expect_rejected(a.host, a.port, a.user, a.password)
        print("UDP ASSOCIATE rejected with reply code %d" % code)
        if code != 7:
            failures.append("UDP: expected reply code 7 (Command not supported), got %d" % code)

    tcp_v6_ip = None
    udp_v6_ip = None
    if a.ipv6_mode != "skip":
        try:
            tcp_v6_ip, warp_v6 = tcp_egress_v6(a.host, a.port, a.user, a.password)
            print("TCP IPv6 egress ip=%s warp=%s" % (tcp_v6_ip, warp_v6))
            if warp_v6 not in ("on", "plus"):
                failures.append("TCP IPv6: warp=%s (expected on|plus)" % warp_v6)
            if a.direct_ipv6 and ipaddress.ip_address(tcp_v6_ip) == ipaddress.ip_address(a.direct_ipv6):
                failures.append("TCP IPv6 egress equals direct host IPv6 (%s): not tunneled" % a.direct_ipv6)
        except Exception as e:  # noqa: BLE001
            if a.ipv6_mode == "required":
                failures.append("TCP IPv6 failed: %s" % e)
            else:
                print("TCP IPv6 unavailable (auto mode, continuing): %s" % e)

        if a.udp_mode == "required" and tcp_v6_ip is not None:
            try:
                v6_udp = udp_egress_concurrent(
                    a.host,
                    a.port,
                    a.user,
                    a.password,
                    concurrency=1,
                    client_addr_mode=a.udp_client_addr,
                    resolver_ip="2620:119:35::35",
                    qtype=28,
                )
                v6_relay_port, udp_v6_ip = v6_udp[0]
                print("UDP IPv6[0] relay_port=%d egress ip=%s" % (v6_relay_port, udp_v6_ip))
                if not same_pool(tcp_v6_ip, udp_v6_ip, prefix=32):
                    failures.append(
                        "UDP IPv6 egress %s is outside TCP IPv6 egress pool %s/32" % (udp_v6_ip, tcp_v6_ip)
                    )
                if a.direct_ipv6 and ipaddress.ip_address(udp_v6_ip) == ipaddress.ip_address(a.direct_ipv6):
                    failures.append("UDP IPv6 egress equals direct host IPv6 (%s): not tunneled" % a.direct_ipv6)
            except Exception as e:  # noqa: BLE001
                if a.ipv6_mode == "required":
                    failures.append("UDP IPv6 failed: %s" % e)
                else:
                    print("UDP IPv6 unavailable (auto mode, continuing): %s" % e)

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1

    v6_note = ""
    if a.ipv6_mode != "skip":
        if tcp_v6_ip and udp_v6_ip:
            v6_note = "; IPv6 TCP (%s) + UDP (%s) OK" % (tcp_v6_ip, udp_v6_ip)
        elif tcp_v6_ip:
            v6_note = "; IPv6 TCP (%s) OK" % tcp_v6_ip
        else:
            v6_note = "; IPv6 unavailable"

    if a.udp_mode == "required":
        udp_ips = ",".join(ip for _, ip in udp_results)
        print("PASS: TCP (%s) and %d UDP session(s) (%s) all egress via WARP%s" % (tcp_ip, len(udp_results), udp_ips, v6_note))
    elif a.udp_mode == "rejected":
        print("PASS: TCP (%s) egresses via WARP and UDP ASSOCIATE rejected as expected (TCP-only)%s" % (tcp_ip, v6_note))
    else:
        print("PASS: TCP (%s) egresses via WARP (UDP skipped)%s" % (tcp_ip, v6_note))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print("FAIL:", e)
        sys.exit(1)
