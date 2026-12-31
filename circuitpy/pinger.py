"""Heartbeat logic: resolve the host, send the ping, recover from failures."""

from ch9120 import TCP_CLIENT, UDP_CLIENT
from protocol import (NetworkError, build_dns_query, build_request, check_reply,
                      failure_path, parse_dns_reply, parse_ipv4, parse_url, reply_complete)

_DNS_QUERY_ID = 0x5250


class Pinger:
    def __init__(self, link, url, dns_server):
        self._link = link
        self._host, self._port, self._path = parse_url(url)
        self._dns_server = dns_server
        self._literal = parse_ipv4(self._host)
        self._address = self._literal

    def ping(self, status, failure=False):
        """Send one ping carrying a status text. Return the outcome, or raise.

        With failure set, the check goes down at once and notifies its owner.
        """
        if self._address is None:
            self._address = self._resolve()
        path = failure_path(self._path) if failure else self._path
        request = build_request(self._host, self._port, path, status)
        try:
            reply = self._link.exchange(TCP_CLIENT, self._address, self._port, request,
                                        reply_complete)
        except NetworkError:
            self._address = self._literal  # The server may have moved.
            raise
        return check_reply(reply)

    def _resolve(self):
        reply = self._link.exchange(UDP_CLIENT, self._dns_server, 53,
                                    build_dns_query(self._host, _DNS_QUERY_ID))
        return parse_dns_reply(reply, _DNS_QUERY_ID)
