import unittest

import board_harness  # noqa: F401  (adds circuitpy/ to the import path)
from ch9120 import CH9120, TCP_CLIENT, UDP_CLIENT
from emulator import FACTORY, Emulator
from networks import FakeInternet, http_reply
from protocol import NetworkError, build_dns_query, reply_complete

SERVER = b"\x0a\x00\x00\x01"


class Ch9120Test(unittest.TestCase):
    def setUp(self):
        self.internet = FakeInternet()
        self.chip = Emulator(self.internet)
        self.link = self.make_link()

    def make_link(self, static=None):
        return CH9120(self.chip, self.chip.reset, self.chip.config, self.chip.tcpcs,
                      self.chip.idle, static)

    def get(self, link=None):
        return (link or self.link).exchange(TCP_CLIENT, SERVER, 80, b"GET", reply_complete)

    def test_tcp_exchange_returns_the_reply(self):
        self.assertEqual(self.get(), http_reply())
        self.assertEqual(self.internet.requests, [("10.0.0.1", 80, b"GET")])

    def test_udp_exchange_returns_the_datagram(self):
        reply = self.link.exchange(UDP_CLIENT, b"\x01\x01\x01\x01", 53, build_dns_query("x", 1))
        self.assertIn(SERVER, reply)
        self.assertEqual(self.internet.dns_queries[0][:2], ("1.1.1.1", 53))

    def test_changing_peer_does_not_wear_the_eeprom(self):
        for _ in range(5):
            self.link.exchange(UDP_CLIENT, b"\x01\x01\x01\x01", 53, build_dns_query("x", 1))
            self.get()
        self.assertEqual(self.chip.eeprom_writes, 1)

    def test_restarting_does_not_write_the_eeprom_again(self):
        self.get()
        self.get(self.make_link())
        self.assertEqual(self.chip.eeprom_writes, 1)

    def test_changing_the_addressing_is_saved(self):
        gateway = b"\xc0\xa8\x00\x01"
        for last in (50, 51):
            address = b"\xc0\xa8\x00" + bytes([last])
            self.get(self.make_link((address, b"\xff\xff\xff\x00", gateway)))
            self.assertEqual(self.chip.eeprom[0x11], address)
        self.get()
        self.assertEqual(self.chip.eeprom[0x33], b"\x01")

    def test_lost_settings_are_restored(self):
        self.get()
        self.chip.eeprom = dict(FACTORY)
        self.assertEqual(self.get(), http_reply())

    def test_chip_is_held_in_reset_between_exchanges(self):
        self.get()
        self.assertFalse(self.chip.reset.value)

    def test_chip_is_held_in_reset_after_a_failure(self):
        self.internet.online = False
        with self.assertRaises(NetworkError):
            self.get()
        self.assertFalse(self.chip.reset.value)

    def test_dhcp_is_the_default(self):
        self.get()
        self.assertEqual(self.chip.eeprom[0x33], b"\x01")

    def test_static_addressing(self):
        self.get(self.make_link((b"\xc0\xa8\x00\x32", b"\xff\xff\xff\x00", b"\xc0\xa8\x00\x01")))
        self.assertEqual(self.chip.eeprom[0x33], b"\x00")
        self.assertEqual(self.chip.eeprom[0x11], b"\xc0\xa8\x00\x32")
        self.assertEqual(self.chip.eeprom[0x12], b"\xff\xff\xff\x00")
        self.assertEqual(self.chip.eeprom[0x13], b"\xc0\xa8\x00\x01")

    def test_silent_chip_is_reported(self):
        self.chip.mute = True
        with self.assertRaisesRegex(NetworkError, "CH9120"):
            self.get()

    def test_configuration_is_retried_after_a_failure(self):
        self.chip.mute = True
        with self.assertRaises(NetworkError):
            self.get()
        self.chip.mute = False
        self.assertEqual(self.get(), http_reply())


if __name__ == "__main__":
    unittest.main()
