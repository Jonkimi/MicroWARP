#!/usr/bin/env python3
"""SOCKS5 end-to-end check: verify TCP (and UDP) egress through WARP.

Usage:
    socks5_e2e.py HOST PORT [--user U --password P] [--direct-ip IP]
                  [--udp-mode required|rejected|skip]
                  [--udp-concurrency N]
                  [--udp-client-addr zero|bind]

What it does (stdlib only):
  1. TCP  : SOCKS5 CONNECT (IPv4 1.1.1.1:443, TLS) -> /cdn-cgi/trace
            asserts warp=on|plus, records ip=<tcp_ip>
  2. UDP  : depending on --udp-mode:
            - required (default): holds N simultaneous SOCKS5 UDP ASSOCIATE
              sessions open, sends DNS A myip.opendns.com @208.67.222.222 on
              each, and asserts every UDP egress IP is in the same /16 pool as
              <tcp_ip> and differs from --direct-ip.
            - rejected: asserts UDP ASSOCIATE is rejected with SOCKS5 reply
              code 7 (Command not supported), e.g. MASQUE usque l4-socks.
            - skip: skips UDP verification.
  3. --udp-client-addr controls DST.ADDR/DST.PORT in UDP ASSOCIATE:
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


def udp_egress_concurrent(host, port, user, password, concurrency=1, client_addr_mode="zero"):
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

                tid = struct.pack(">H", 0xBEEF + idx)
                query = tid + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00" + qname + b"\x00\x01\x00\x01"
                pkt = b"\x00\x00\x00\x01" + socket.inet_aton("208.67.222.222") + struct.pack(">H", 53) + query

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
            print("UDP[%d] relay_port=%d egress ip=%s" % (idx, relay_port, udp_ip))
            if not same_pool(tcp_ip, udp_ip):
                failures.append(
                    "UDP[%d] egress %s is outside TCP egress pool %s/16" % (idx, udp_ip, tcp_ip)
                )
            if a.direct_ip and udp_ip == a.direct_ip:
                failures.append(
                    "UDP[%d] egress equals direct host IP (%s): not tunneled" % (idx, a.direct_ip)
                )
    elif a.udp_mode == "rejected":
        code = udp_expect_rejected(a.host, a.port, a.user, a.password)
        print("UDP ASSOCIATE rejected with reply code %d" % code)
        if code != 7:
            failures.append("UDP: expected reply code 7 (Command not supported), got %d" % code)

    if failures:
        for f in failures:
            print("FAIL:", f)
        return 1

    if a.udp_mode == "required":
        udp_ips = ",".join(ip for _, ip in udp_results)
        print("PASS: TCP (%s) and %d UDP session(s) (%s) all egress via WARP" % (tcp_ip, len(udp_results), udp_ips))
    elif a.udp_mode == "rejected":
        print("PASS: TCP (%s) egresses via WARP and UDP ASSOCIATE rejected as expected (TCP-only)" % tcp_ip)
    else:
        print("PASS: TCP (%s) egresses via WARP (UDP skipped)" % tcp_ip)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        print("FAIL:", e)
        sys.exit(1)
