"""Run the real circuitpy/code.py on a PC with emulated hardware."""

import contextlib
import io
import os
import pathlib
import runpy
import sys
import types
from unittest import mock

from emulator import Emulator, Pin

CIRCUITPY = pathlib.Path(__file__).resolve().parent.parent / "circuitpy"
# Appended, not prepended: code.py would otherwise shadow the stdlib module.
sys.path.append(str(CIRCUITPY))
# Keep __pycache__ out of the folder that is copied to the board.
sys.dont_write_bytecode = True


class PowerOff(BaseException):
    """Raised from time.sleep() to end the endless main loop."""


class Restart(BaseException):
    """Raised by supervisor.reload()."""


class WatchdogExpired(BaseException):
    """Raised when the firmware leaves the watchdog unfed for too long."""


class Watchdog:
    def __init__(self, chip):
        self._chip = chip
        self.timeout = None
        self.mode = None
        self.fed_at = 0.0

    def feed(self):
        self.fed_at = self._chip.now

    def check(self):
        if self.mode and self._chip.now - self.fed_at > self.timeout:
            raise WatchdogExpired()


class DigitalInOut:
    """CircuitPython pin interface on top of an emulated pin."""

    def __init__(self, pin):
        self._pin = pin

    def switch_to_output(self, value=False):
        self._pin.value = value

    def switch_to_input(self, pull=None):
        pass

    @property
    def value(self):
        return self._pin.value

    @value.setter
    def value(self, value):
        self._pin.value = value


def run_board(network, settings, seconds, on_reload=lambda: None, start_cause="RESET_PIN"):
    """Run code.py for a virtual duration, across the restarts it asks for.

    Return (console output, chip). chip.light lists the colors sent to the RGB
    LED, as (time, color) pairs.
    """
    chip = Emulator(network)
    chip.light = []
    watchdog = Watchdog(chip)
    light_pin = Pin(False)

    def sleep(duration):
        chip.idle(duration)
        watchdog.check()
        if chip.now >= seconds:
            raise PowerOff()

    def make_pin(name):
        pin = {"GP17": chip.tcpcs, "GP18": chip.config, "GP19": chip.reset,
               "GP25": light_pin}[name]
        return DigitalInOut(pin)

    def neopixel_write(pin, color):
        assert pin._pin is light_pin and len(color) == 3
        chip.light.append((chip.now, bytes(color)))

    def make_uart(tx, rx, baudrate, timeout, receiver_buffer_size):
        assert (tx, rx, baudrate) == ("GP20", "GP21", 9600)
        return chip

    class Cpu:
        @property
        def reset_reason(self):
            # Observed: after a software reset, enabling the watchdog changes
            # the reported cause.
            disturbed = start_cause == "SOFTWARE" and watchdog.mode
            return "microcontroller.ResetReason." + ("WATCHDOG" if disturbed else start_cause)

    def reload():
        watchdog.mode = None
        on_reload()
        raise Restart()

    modules = {
        "board": types.SimpleNamespace(**{"GP%d" % n: "GP%d" % n for n in (17, 18, 19, 20, 21, 25)}),
        "busio": types.SimpleNamespace(UART=make_uart),
        "digitalio": types.SimpleNamespace(DigitalInOut=make_pin,
                                           Pull=types.SimpleNamespace(UP="UP")),
        "microcontroller": types.SimpleNamespace(watchdog=watchdog, cpu=Cpu()),
        "neopixel_write": types.SimpleNamespace(neopixel_write=neopixel_write),
        "supervisor": types.SimpleNamespace(reload=reload),
        "watchdog": types.SimpleNamespace(WatchDogMode=types.SimpleNamespace(RESET="RESET")),
    }
    output = io.StringIO()
    with mock.patch.dict(sys.modules, modules), \
            mock.patch.dict(os.environ, settings), \
            mock.patch("time.sleep", sleep), \
            mock.patch("time.monotonic", lambda: chip.now), \
            contextlib.redirect_stdout(output), \
            contextlib.suppress(PowerOff):
        while True:
            try:
                runpy.run_path(str(CIRCUITPY / "code.py"), run_name="__main__")
                break
            except Restart:
                chip.reset.value = False
                chip.reset.value = True
    return output.getvalue(), chip
