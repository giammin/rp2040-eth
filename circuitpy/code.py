"""Power and Internet heartbeat for the Waveshare RP2040-ETH board.

The settings are in settings.toml. Saving that file restarts this program.
"""

import os
import time

import board
import busio
import digitalio
import microcontroller
import supervisor
from neopixel_write import neopixel_write
from watchdog import WatchDogMode

from ch9120 import BAUDRATE, CH9120
from led import (ACCEPTED, DEFAULT_COLORS, DEFAULT_INTERVAL, FAILED, REJECTED, SENDING,
                 StatusLight)
from pinger import Pinger
from protocol import PingRejected, format_uptime, parse_ipv4

RETRY_SECONDS = 15
POWER_LOSS_SECONDS = 60  # How long a reported power loss keeps the check down.
POWER_ON_SECONDS = 10
MAXIMUM_FAILURES = 60  # Then start over with a clean program state.
MINIMUM_INTERVAL = 60  # healthchecks.io drops pings above 5 per minute.


def idle(seconds):
    """Wait while keeping the watchdog fed and the light flashing."""
    while seconds > 0:
        microcontroller.watchdog.feed()
        step = light.advance(min(seconds, 1))
        time.sleep(step)
        seconds -= step


def address_setting(name, default=""):
    address = parse_ipv4(os.getenv(name, default))
    if address is None:
        raise ValueError(name + " must be an IPv4 address")
    return address


def interval_setting(name, default, minimum):
    text = str(os.getenv(name, default))
    if not text.isdigit() or int(text) < minimum:
        raise ValueError("%s must be at least %d seconds" % (name, minimum))
    return int(text)


def static_setting():
    if not os.getenv("STATIC_IP"):
        return None
    return tuple(address_setting(name) for name in ("STATIC_IP", "SUBNET_MASK", "GATEWAY"))


def build_light():
    pin = digitalio.DigitalInOut(board.GP25)
    pin.switch_to_output(value=False)
    return StatusLight(lambda color: neopixel_write(pin, color))


def configure_light():
    colors = {state: os.getenv(state, color) for state, color in DEFAULT_COLORS.items()}
    light.configure(colors, interval_setting("LED_INTERVAL", DEFAULT_INTERVAL, 1))


def build_pinger():
    dns_server = address_setting("DNS_SERVER", "1.1.1.1")
    static = static_setting()
    reset = digitalio.DigitalInOut(board.GP19)
    reset.switch_to_output(value=False)
    config = digitalio.DigitalInOut(board.GP18)
    config.switch_to_output(value=True)
    tcpcs = digitalio.DigitalInOut(board.GP17)
    tcpcs.switch_to_input(pull=digitalio.Pull.UP)
    uart = busio.UART(tx=board.GP20, rx=board.GP21, baudrate=BAUDRATE, timeout=0,
                      receiver_buffer_size=1024)
    link = CH9120(uart, reset, config, tcpcs, idle, static)
    return Pinger(link, os.getenv("PING_URL", ""), dns_server)


def run(pinger, interval):
    # Read before enabling the watchdog, which alters the reported cause.
    cause = str(microcontroller.cpu.reset_reason).split(".")[-1].replace("_", " ").lower()
    microcontroller.watchdog.timeout = 8  # The RP2040 maximum.
    microcontroller.watchdog.mode = WatchDogMode.RESET
    # A program reload keeps the start cause, so a short uptime is also needed to
    # recognize a real power-on.
    power_lost = cause == "power on" and time.monotonic() < POWER_ON_SECONDS
    failures = 0
    while failures < MAXIMUM_FAILURES:
        # Both values live in RAM or in a register, never in flash.
        status = "uptime %s, last start: %s" % (format_uptime(time.monotonic()), cause)
        delay = interval
        if power_lost:
            # Outages shorter than the grace time would otherwise go unnoticed.
            # The regular ping that follows turns the check green again.
            status = "power restored, " + status
            delay = POWER_LOSS_SECONDS
        light.show(SENDING)
        try:
            print("Ping OK:", pinger.ping(status, failure=power_lost), "-", status)
            light.show(ACCEPTED)
            power_lost = False
            failures = 0
        except PingRejected as error:
            print("Ping rejected, check PING_URL:", error)
            light.show(REJECTED)
            power_lost = False
            failures = 0
        except Exception as error:  # An unattended device must keep trying.
            print("Ping failed:", repr(error))
            light.show(FAILED)
            failures += 1
            delay = RETRY_SECONDS
        idle(delay)
    supervisor.reload()  # Unlike a reset, this preserves the uptime and the start cause.


light = build_light()
try:
    configure_light()  # First, so that the errors below use the chosen color.
    settings = build_pinger(), interval_setting("PING_INTERVAL", 60, MINIMUM_INTERVAL)
except ValueError as error:
    print("Error in settings.toml:", error)
    light.show(REJECTED)
    while True:  # Until the file is saved again, which restarts the program.
        idle(1)
else:
    run(*settings)
