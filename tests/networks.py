"""Network back ends for the CH9120 emulator."""

import socket


def dns_reply(query, *addresses, rcode=0):
    """Build a reply holding a CNAME followed by the given A records."""
    header = query[:2] + bytes([0x81, 0x80 | rcode, 0, 1, 0, len(addresses) + 1, 0, 0, 0, 0])
    cname = b"\xc0\x0c\x00\x05\x00\x01\x00\x00\x00\x3c\x00\x04\x01x\xc0\x0c"
    records = b"".join(
        b"\xc0\x0c\x00\x01\x00\x01\x00\x00\x00\x3c\x00\x04" + bytes(address)
        for address in addresses)
    return header + query[12:] + cname + records


def http_reply(status="200 OK", body=b"OK"):
    head = "HTTP/1.1 %s\r\nServer: nginx\r\nContent-Length: %d\r\n\r\n" % (status, len(body))
    return head.encode() + body


class FakeInternet:
    """In-memory DNS and web server."""

    def __init__(self):
        self.online = True
        self.address = (10, 0, 0, 1)
        self.reply = http_reply()
        self.dns_queries = []
        self.requests = []

    def udp(self, ip, port, data):
        if not self.online:
            return None
        self.dns_queries.append((ip, port, data))
        return dns_reply(data, self.address)

    def tcp(self, ip, port, data):
        if not self.online or ip != ".".join(map(str, self.address)):
            return None
        if data is None:
            return b""
        self.requests.append((ip, port, data))
        return self.reply


class RealInternet:
    """Bridge to real sockets, used by live_ping.py."""

    def udp(self, ip, port, data):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(3)
            sock.sendto(data, (ip, port))
            try:
                return sock.recv(512)
            except OSError:
                return None

    def tcp(self, ip, port, data):
        try:
            with socket.create_connection((ip, port), timeout=5) as sock:
                if data is None:
                    return b""
                sock.sendall(data)
                reply = b""
                while chunk := sock.recv(1024):
                    reply += chunk
                return reply
        except OSError:
            return None
