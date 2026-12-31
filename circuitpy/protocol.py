"""URL, DNS and HTTP helpers. Pure functions, no hardware access."""


class NetworkError(Exception):
    """The ping did not reach the server, or no usable reply came back."""


class PingRejected(Exception):
    """The server answered but did not accept the ping."""


def parse_url(url):
    """Split a URL into (host, port, path).

    An https URL is accepted for convenience and sent over plain HTTP, because
    the CH9120 has no TLS support.
    """
    scheme, _, rest = url.strip().partition("://")
    scheme = scheme.lower()
    if scheme not in ("http", "https") or not rest:
        raise ValueError("PING_URL must start with http:// or https://")
    if " " in rest:
        raise ValueError("PING_URL must not contain spaces")
    authority, _, path = rest.partition("/")
    host, _, port = authority.partition(":")
    if not host or (port and not port.isdigit()):
        raise ValueError("PING_URL has an invalid host or port")
    if port and scheme == "https":
        raise ValueError("PING_URL cannot combine https with a custom port")
    return host, int(port or 80), "/" + path


def failure_path(path):
    """Return the healthchecks.io path that reports a failure for a ping path."""
    path, separator, query = path.partition("?")
    return path.rstrip("/") + "/fail" + separator + query


def parse_ipv4(text):
    """Return the four address bytes, or None when text is not an IPv4 address."""
    parts = text.split(".")
    if len(parts) != 4:
        return None
    for part in parts:
        if not part.isdigit() or int(part) > 255:
            return None
    return bytes([int(part) for part in parts])


def build_dns_query(host, query_id):
    """Build a recursive A query."""
    question = b""
    for label in host.split("."):
        question += bytes([len(label)]) + label.encode()
    return (query_id.to_bytes(2, "big") + b"\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
            + question + b"\x00\x00\x01\x00\x01")


def parse_dns_reply(data, query_id):
    """Return the four bytes of the first A record."""
    try:
        if _uint16(data, 0) != query_id:
            raise NetworkError("DNS reply does not match the query")
        if data[3] & 0x0F:
            raise NetworkError("DNS error code %d" % (data[3] & 0x0F))
        position = 12
        for _ in range(_uint16(data, 4)):
            position = _skip_name(data, position) + 4
        for _ in range(_uint16(data, 6)):
            position = _skip_name(data, position)
            record_type = _uint16(data, position)
            length = _uint16(data, position + 8)
            position += 10 + length
            if record_type == 1 and length == 4 and position <= len(data):
                return data[position - 4:position]
    except IndexError:
        raise NetworkError("DNS reply is truncated")
    raise NetworkError("DNS reply has no IPv4 address")


def _uint16(data, position):
    return data[position] << 8 | data[position + 1]


def _skip_name(data, position):
    while True:
        length = data[position]
        if length & 0xC0 == 0xC0:
            return position + 2
        position += 1 + length
        if length == 0:
            return position


def build_request(host, port, path, body):
    """Build a POST request with an ASCII body. HTTP/1.0 rules out chunked replies."""
    if port != 80:
        host = "%s:%d" % (host, port)
    return ("POST %s HTTP/1.0\r\nHost: %s\r\nUser-Agent: rp2040-eth-ping\r\n"
            "Content-Type: text/plain\r\nContent-Length: %d\r\n"
            "Connection: close\r\n\r\n%s" % (path, host, len(body), body)).encode()


def reply_complete(data):
    """Tell whether data holds the headers and the whole announced body."""
    head, separator, body = data.partition(b"\r\n\r\n")
    if not separator:
        return False
    for line in head.split(b"\r\n"):
        name, _, value = line.partition(b":")
        if name.lower() == b"content-length":
            return len(body) >= int(value)
    return False


def check_reply(data):
    """Return a short description of an accepted ping, or raise."""
    if not data.startswith(b"HTTP/"):
        raise NetworkError("reply is not HTTP")
    head, _, body = data.partition(b"\r\n\r\n")
    status = int(head.split(b" ")[1])
    summary = "%d %s" % (status, body[:80])
    # healthchecks.io reports unknown checks as "200 OK (not found)".
    if status // 100 != 2 or body.startswith(b"OK ("):
        raise PingRejected(summary)
    return summary


def format_uptime(seconds):
    """Format a duration as days and hours:minutes:seconds."""
    minutes, seconds = divmod(int(seconds), 60)
    hours, minutes = divmod(minutes, 60)
    days, hours = divmod(hours, 24)
    return "%dd %02d:%02d:%02d" % (days, hours, minutes, seconds)
