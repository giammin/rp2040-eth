"""End-to-end tests: the real code.py against an emulated chip and network."""

import unittest

from board_harness import run_board
from networks import FakeInternet, http_reply

URL = {"PING_URL": "https://hc-ping.com/abc", "PING_INTERVAL": "300"}
HOUR = 3600

# Colors of the RGB LED, as red, green, blue.
OFF = b"\x00\x00\x00"
BLUE = b"\x00\x00\x20"
GREEN = b"\x00\x20\x00"
RED = b"\x20\x00\x00"
YELLOW = b"\x20\x14\x00"


def pulses(chip, *colors):
    """Return the times at which the LED was lit with one of the colors."""
    return [time for time, color in chip.light if color in colors]


class FirmwareTest(unittest.TestCase):
    def setUp(self):
        self.internet = FakeInternet()

    def test_pings_at_the_configured_interval(self):
        output, _ = run_board(self.internet, URL, HOUR)
        self.assertIn(len(self.internet.requests), (11, 12))
        self.assertIn(b"POST /abc HTTP/1.0\r\nHost: hc-ping.com\r\n", self.internet.requests[0][2])
        self.assertIn("Ping OK", output)

    def test_ping_carries_uptime_and_start_cause(self):
        run_board(self.internet, URL, HOUR)
        first, second = [data.split(b"\r\n\r\n")[1] for _, _, data in self.internet.requests[:2]]
        self.assertRegex(first, rb"^uptime 0d 00:00:\d\d, last start: reset pin$")
        self.assertRegex(second, rb"^uptime 0d 00:05:\d\d, last start: reset pin$")

    def paths(self):
        return [data.split(b" ")[1] for _, _, data in self.internet.requests]

    def test_power_loss_is_reported_once_before_the_regular_pings(self):
        run_board(self.internet, URL, HOUR, start_cause="POWER_ON")
        self.assertEqual(self.paths()[0], b"/abc/fail")
        self.assertEqual(set(self.paths()[1:]), {b"/abc"})
        self.assertIn(b"power restored, uptime 0d 00:00:0", self.internet.requests[0][2])
        self.assertNotIn(b"power restored", self.internet.requests[1][2])

    def test_check_turns_green_shortly_after_the_power_loss_report(self):
        run_board(self.internet, URL, 100, start_cause="POWER_ON")
        self.assertEqual(self.paths(), [b"/abc/fail", b"/abc"])

    def test_check_stays_red_long_enough_to_be_noticed(self):
        run_board(self.internet, URL, 60, start_cause="POWER_ON")
        self.assertEqual(self.paths(), [b"/abc/fail"])

    def test_power_loss_report_waits_for_the_network(self):
        original = self.internet.udp

        def udp(ip, port, data):
            attempts.append(1)
            self.internet.online = len(attempts) > 25
            return original(ip, port, data)

        attempts = []
        self.internet.udp = udp
        run_board(self.internet, URL, HOUR, start_cause="POWER_ON")
        self.assertEqual(self.paths()[:2], [b"/abc/fail", b"/abc"])

    def test_refused_power_loss_report_does_not_stop_the_pings(self):
        original = self.internet.tcp

        def tcp(ip, port, data):
            reply = original(ip, port, data)
            refused = data and b"/fail" in data
            return http_reply("404 Not Found", b"not found") if refused else reply

        self.internet.tcp = tcp
        run_board(self.internet, URL, HOUR, start_cause="POWER_ON")
        self.assertEqual(self.paths().count(b"/abc/fail"), 1)
        self.assertGreater(self.paths().count(b"/abc"), 5)

    def test_start_cause_is_not_disturbed_by_the_watchdog(self):
        run_board(self.internet, URL, 60, start_cause="SOFTWARE")
        self.assertIn(b"last start: software", self.internet.requests[0][2])

    def test_reloads_after_a_long_run_of_failures_keeping_the_uptime(self):
        original = self.internet.udp

        def udp(ip, port, data):
            self.internet.online = self.reloads == 1
            return original(ip, port, data)

        self.internet.udp = udp
        self.reloads = 0

        def count():
            self.reloads += 1

        run_board(self.internet, URL, 3 * HOUR, on_reload=count, start_cause="POWER_ON")
        self.assertEqual(self.reloads, 1)
        self.assertNotIn(b"/abc/fail", self.paths())  # A reload is not a power loss.
        self.assertRegex(self.internet.requests[0][2], rb"uptime 0d 00:[45]\d|uptime 0d 01:")

    def test_steady_operation_resolves_the_host_once(self):
        run_board(self.internet, URL, 24 * HOUR)
        self.assertEqual(len(self.internet.dns_queries), 1)

    def test_resumes_when_the_router_boots_after_the_board(self):
        internet = self.internet
        internet.online = False
        original = internet.udp

        def udp(ip, port, data):
            attempts.append(1)
            internet.online = len(attempts) > 25
            return original(ip, port, data)

        attempts = []
        internet.udp = udp
        run_board(internet, URL, HOUR)
        self.assertTrue(internet.requests)

    def test_follows_the_server_to_a_new_address(self):
        original = self.internet.tcp

        def tcp(ip, port, data):
            reply = original(ip, port, data)
            if data is not None:
                self.internet.address = (10, 0, 0, 2)
            return reply

        self.internet.tcp = tcp
        run_board(self.internet, URL, HOUR / 4)  # Well before the automatic restart.
        self.assertEqual(self.internet.requests[0][0], "10.0.0.1")
        self.assertEqual(self.internet.requests[1][0], "10.0.0.2")

    def test_long_outage_does_not_wear_the_eeprom(self):
        original = self.internet.tcp

        def tcp(ip, port, data):
            reply = original(ip, port, data)
            if data is not None:
                self.internet.online = False
            return reply

        self.internet.tcp = tcp
        _, chip = run_board(self.internet, URL, 24 * HOUR)
        self.assertEqual(chip.eeprom_writes, 1)

    def test_unreachable_server_with_working_dns_does_not_wear_the_eeprom(self):
        self.internet.tcp = lambda ip, port, data: None
        _, chip = run_board(self.internet, URL, 24 * HOUR)
        self.assertEqual(chip.eeprom_writes, 1)

    def test_wrong_uuid_is_reported_and_does_not_trigger_dns(self):
        self.internet.reply = http_reply(body=b"OK (not found)")
        output, _ = run_board(self.internet, URL, HOUR)
        self.assertIn("Ping rejected", output)
        self.assertIn("not found", output)
        self.assertNotIn("Ping OK", output)
        self.assertEqual(len(self.internet.dns_queries), 1)

    def test_two_failures_in_a_row_stay_within_the_alert_margin(self):
        original = self.internet.tcp

        def tcp(ip, port, data):
            # Every failure triggers a DNS query, which counts the attempts.
            if len(self.internet.requests) == 1 and len(self.internet.dns_queries) < 3:
                return None
            return original(ip, port, data)

        self.internet.tcp = tcp
        run_board(self.internet, {**URL, "PING_INTERVAL": "60"}, HOUR / 4)
        uptimes = []
        for _, _, data in self.internet.requests[:2]:
            hours, minutes, seconds = data.split(b"uptime 0d ")[1][:8].split(b":")
            uptimes.append(int(hours) * 3600 + int(minutes) * 60 + int(seconds))
        # healthchecks.io: period 1 minute plus grace 3 minutes.
        self.assertLess(uptimes[1] - uptimes[0], 4 * 60 - 20)

    def test_numeric_address_skips_dns(self):
        run_board(self.internet, {"PING_URL": "http://10.0.0.1:8000/x"}, HOUR)
        self.assertEqual(self.internet.dns_queries, [])
        self.assertEqual(self.internet.requests[0][1], 8000)

    def test_custom_dns_server(self):
        run_board(self.internet, {**URL, "DNS_SERVER": "192.168.1.1"}, 60)
        self.assertEqual(self.internet.dns_queries[0][0], "192.168.1.1")

    def test_static_address(self):
        _, chip = run_board(self.internet, {**URL, "STATIC_IP": "192.168.1.50",
                                            "SUBNET_MASK": "255.255.255.0",
                                            "GATEWAY": "192.168.1.1"}, 60)
        self.assertEqual(chip.eeprom[0x11], b"\xc0\xa8\x01\x32")
        self.assertTrue(self.internet.requests)

    def test_invalid_settings_stop_with_an_explanation(self):
        cases = {
            "PING_URL": {"PING_URL": ""},
            "http": {"PING_URL": "hc-ping.com/abc"},
            "PING_INTERVAL": {**URL, "PING_INTERVAL": "10"},
            "DNS_SERVER": {**URL, "DNS_SERVER": "dns.google"},
            "GATEWAY": {**URL, "STATIC_IP": "192.168.1.50", "SUBNET_MASK": "255.255.255.0"},
        }
        for expected, settings in cases.items():
            with self.subTest(expected):
                output, chip = run_board(self.internet, settings, HOUR)
                self.assertIn("settings.toml", output)
                self.assertIn(expected, output)
                self.assertEqual(self.internet.requests, [])

    def assert_pulsing(self, chip, seconds):
        """Check that the LED never stays on, nor dark for as long as after a crash."""
        for (start, color), (end, _) in zip(chip.light, chip.light[1:]):
            self.assertLess(end - start, 15.1 if color == OFF else 0.3)
        self.assertLess(seconds - chip.light[-1][0], 15.1)

    def test_light_is_blue_while_sending_then_green_every_15_seconds(self):
        _, chip = run_board(self.internet, URL, 200)
        blue, green = pulses(chip, BLUE), pulses(chip, GREEN)
        self.assertEqual(blue[0], 0)
        self.assertLess(blue[-1], green[0])
        for previous, following in zip(blue, blue[1:]):
            self.assertAlmostEqual(following - previous, 1, delta=0.1)
        for previous, following in zip(green, green[1:]):
            self.assertAlmostEqual(following - previous, 15, delta=0.1)
        self.assertEqual(pulses(chip, RED, YELLOW), [])
        self.assert_pulsing(chip, 200)

    def test_light_is_red_without_a_network_and_green_once_it_is_back(self):
        original = self.internet.udp

        def udp(ip, port, data):
            attempts.append(1)
            self.internet.online = len(attempts) > 25
            return original(ip, port, data)

        attempts = []
        self.internet.udp = udp
        _, chip = run_board(self.internet, URL, HOUR)
        self.assertEqual(len(pulses(chip, RED)), 2)  # One for each failed attempt.
        self.assertLess(pulses(chip, RED)[-1], pulses(chip, GREEN)[0])
        self.assert_pulsing(chip, HOUR)

    def test_light_is_yellow_when_the_ping_is_rejected(self):
        self.internet.reply = http_reply(body=b"OK (not found)")
        _, chip = run_board(self.internet, URL, HOUR)
        self.assertTrue(pulses(chip, YELLOW))
        self.assertEqual(pulses(chip, GREEN, RED), [])
        self.assert_pulsing(chip, HOUR)

    def test_light_is_yellow_when_the_settings_are_invalid(self):
        _, chip = run_board(self.internet, {"PING_URL": ""}, HOUR)
        self.assertEqual(len(pulses(chip, YELLOW)), HOUR / 15)
        self.assertEqual(pulses(chip, BLUE, GREEN, RED), [])
        self.assert_pulsing(chip, HOUR)

    def test_light_does_not_delay_the_pings(self):
        run_board(self.internet, {**URL, "PING_INTERVAL": "60"}, HOUR)
        self.assertEqual(len(self.internet.requests), 57)  # As many as without the light.

    def test_light_interval_and_colors_are_configurable(self):
        self.internet.reply = http_reply(body=b"OK (not found)")
        _, chip = run_board(self.internet, {**URL, "LED_INTERVAL": "5", "LED_SENDING": "white",
                                            "LED_REJECTED": "purple"}, 200)
        purple = pulses(chip, b"\x20\x00\x20")
        for previous, following in zip(purple, purple[1:]):
            self.assertAlmostEqual(following - previous, 5, delta=0.1)
        self.assertTrue(purple)
        self.assertTrue(pulses(chip, b"\x20\x20\x20"))
        self.assertEqual(pulses(chip, BLUE, GREEN, RED, YELLOW), [])

    def test_light_can_be_turned_off_for_a_state(self):
        _, chip = run_board(self.internet, {**URL, "LED_OK": "off"}, 200)
        self.assertTrue(pulses(chip, BLUE))
        self.assertEqual(pulses(chip, GREEN, RED, YELLOW), [])

    def test_invalid_light_settings_are_shown_with_the_default_light(self):
        for name, value in (("LED_INTERVAL", "0"), ("LED_INTERVAL", "often"), ("LED_OK", "pink")):
            with self.subTest(name=name, value=value):
                output, chip = run_board(self.internet, {**URL, "LED_REJECTED": "purple",
                                                         name: value}, HOUR)
                self.assertIn("settings.toml: " + name, output)
                self.assertEqual(len(pulses(chip, YELLOW)), HOUR / 15)
                self.assertEqual(self.internet.requests, [])

    def test_other_invalid_settings_use_the_configured_light(self):
        _, chip = run_board(self.internet, {"PING_URL": "", "LED_REJECTED": "purple"}, HOUR)
        self.assertTrue(pulses(chip, b"\x20\x00\x20"))
        self.assertEqual(pulses(chip, YELLOW), [])


if __name__ == "__main__":
    unittest.main()
