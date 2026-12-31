import unittest

import board_harness  # noqa: F401  (adds circuitpy/ to the import path)
import protocol
from networks import dns_reply, http_reply


class ParseUrlTest(unittest.TestCase):
    def test_http_url(self):
        self.assertEqual(protocol.parse_url("http://hc-ping.com/abc"),
                         ("hc-ping.com", 80, "/abc"))

    def test_https_url_is_sent_over_plain_http(self):
        self.assertEqual(protocol.parse_url("https://hc-ping.com/abc"),
                         ("hc-ping.com", 80, "/abc"))

    def test_custom_port_and_query(self):
        self.assertEqual(protocol.parse_url("http://10.0.0.2:8000/ping/x?create=1"),
                         ("10.0.0.2", 8000, "/ping/x?create=1"))

    def test_missing_path_becomes_root(self):
        self.assertEqual(protocol.parse_url("http://example.com"), ("example.com", 80, "/"))

    def test_invalid_urls_are_refused(self):
        for url in ("", "hc-ping.com/abc", "ftp://x/y", "http:///abc", "http://x:port/",
                    "https://x:8443/abc", "http://x/a b"):
            with self.subTest(url=url), self.assertRaises(ValueError):
                protocol.parse_url(url)


class FailurePathTest(unittest.TestCase):
    def test_suffix_goes_before_the_query(self):
        for path, expected in (("/abc", "/abc/fail"), ("/abc/", "/abc/fail"),
                               ("/key/slug?create=1", "/key/slug/fail?create=1")):
            with self.subTest(path=path):
                self.assertEqual(protocol.failure_path(path), expected)


class ParseIpv4Test(unittest.TestCase):
    def test_address(self):
        self.assertEqual(protocol.parse_ipv4("192.168.1.10"), b"\xc0\xa8\x01\x0a")

    def test_other_text_is_not_an_address(self):
        for text in ("hc-ping.com", "1.2.3", "1.2.3.256", "1.2.3.4.5", "1.2..4", ""):
            with self.subTest(text=text):
                self.assertIsNone(protocol.parse_ipv4(text))


class DnsTest(unittest.TestCase):
    def test_query_encodes_the_host_as_an_a_lookup(self):
        self.assertEqual(
            protocol.build_dns_query("hc-ping.com", 0x1234),
            b"\x12\x34\x01\x00\x00\x01\x00\x00\x00\x00\x00\x00"
            b"\x07hc-ping\x03com\x00\x00\x01\x00\x01")

    def test_reply_returns_the_first_a_record_after_a_cname(self):
        query = protocol.build_dns_query("hc-ping.com", 7)
        reply = dns_reply(query, (1, 2, 3, 4), (5, 6, 7, 8))
        self.assertEqual(protocol.parse_dns_reply(reply, 7), b"\x01\x02\x03\x04")

    def test_unusable_replies_are_network_errors(self):
        query = protocol.build_dns_query("hc-ping.com", 7)
        good = dns_reply(query, (1, 2, 3, 4))
        cases = {"truncated": good[:-2], "other id": b"\x00\x08" + good[2:],
                 "name error": dns_reply(query, rcode=3), "no address": dns_reply(query),
                 "empty": b""}
        for name, reply in cases.items():
            with self.subTest(name), self.assertRaises(protocol.NetworkError):
                protocol.parse_dns_reply(reply, 7)


class HttpTest(unittest.TestCase):
    def test_request(self):
        request = protocol.build_request("hc-ping.com", 80, "/abc", "hello")
        lines = request.split(b"\r\n")
        self.assertEqual(lines[0], b"POST /abc HTTP/1.0")
        self.assertIn(b"Host: hc-ping.com", lines)
        self.assertIn(b"User-Agent: rp2040-eth", lines)
        self.assertIn(b"Content-Length: 5", lines)
        self.assertTrue(request.endswith(b"\r\n\r\nhello"))

    def test_host_header_carries_a_custom_port(self):
        self.assertIn(b"Host: x:8000\r\n", protocol.build_request("x", 8000, "/", ""))

    def test_reply_is_complete_only_with_its_whole_body(self):
        reply = http_reply(body=b"OK")
        self.assertTrue(protocol.reply_complete(reply))
        self.assertFalse(protocol.reply_complete(reply[:-1]))
        self.assertFalse(protocol.reply_complete(reply[:20]))

    def test_accepted_replies(self):
        protocol.check_reply(http_reply())
        protocol.check_reply(http_reply("201 Created", b"Created"))

    def test_rejected_replies(self):
        # healthchecks.io answers 200 even when the UUID does not exist.
        for reply in (http_reply(body=b"OK (not found)"), http_reply(body=b"OK (rate limited)"),
                      http_reply("400 Bad Request", b"invalid url format"),
                      http_reply("301 Moved Permanently", b"")):
            with self.subTest(reply=reply), self.assertRaises(protocol.PingRejected):
                protocol.check_reply(reply)

    def test_non_http_reply_is_a_network_error(self):
        with self.assertRaises(protocol.NetworkError):
            protocol.check_reply(b"garbage")


class FormatUptimeTest(unittest.TestCase):
    def test_format(self):
        self.assertEqual(protocol.format_uptime(59.9), "0d 00:00:59")
        self.assertEqual(protocol.format_uptime(3 * 86400 + 4 * 3600 + 5 * 60 + 6), "3d 04:05:06")


if __name__ == "__main__":
    unittest.main()
