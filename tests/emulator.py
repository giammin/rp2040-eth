"""Behavioural model of the CH9120 as seen from the RP2040 pins and UART.

Time is virtual: it only advances through Emulator.idle(), so the tests run
instantly. The network behind the chip is an injected object with two methods:
    tcp(ip, port, data) -> reply bytes, or None when the connection fails
    udp(ip, port, data) -> reply bytes, or None when nothing answers
tcp() is called with data=None to probe whether the connection can be opened.

The behaviour marked "Observed" was measured on a real board.
"""

BOOT_SECONDS = 0.4
LINK_SECONDS = 3.0  # Ethernet negotiation plus DHCP.
SAVE_SECONDS = 1.0

FACTORY = {
    0x10: b"\x01", 0x11: b"\xc0\xa8\x01\xc8", 0x12: b"\xff\xff\xff\x00",
    0x13: b"\xc0\xa8\x01\x01", 0x14: b"\xd0\x07", 0x15: b"\xc0\xa8\x01\x64", 0x16: b"\xe8\x03",
    0x21: b"\x80\x25\x00\x00", 0x33: b"\x00",
}

_PAYLOAD_LENGTHS = {
    0x0D: 0, 0x0E: 0, 0x10: 1, 0x11: 4, 0x12: 4, 0x13: 4, 0x14: 2, 0x15: 4,
    0x16: 2, 0x17: 1, 0x21: 4, 0x22: 3, 0x33: 1,
}


class Pin:
    def __init__(self, value, on_change=None):
        self._value = value
        self._on_change = on_change

    @property
    def value(self):
        return self._value

    @value.setter
    def value(self, value):
        changed = value != self._value
        self._value = value
        if changed and self._on_change:
            self._on_change()


class Emulator:
    def __init__(self, network):
        self.network = network
        self.now = 0.0
        self.eeprom = dict(FACTORY)
        self.eeprom_writes = 0
        self._saved_at = -SAVE_SECONDS
        self.mute = False  # Simulates a dead or absent chip.
        self.reset = Pin(True, self._restart)
        self.config = Pin(True)
        self.tcpcs = self
        self._restart()

    def _restart(self):
        # Observed: a reset soon after a save restores the factory settings.
        if self.now - self._saved_at < SAVE_SECONDS:
            self.eeprom = dict(FACTORY)
        self._started = self.now
        self._ram = dict(self.eeprom)
        self._active = dict(self.eeprom)
        self._dhcp_command_pending = False
        self._stuck = False
        self._rx = b"\x00"  # Observed: a stray byte at every start.
        self._connected = False

    def idle(self, seconds):
        self.now += seconds

    # TCPCS pin: low when the TCP client is connected.
    @property
    def value(self):
        if not self._connected and self._link_up() and self._active[0x10] == b"\x01":
            self._connected = self.network.tcp(*self._target(), None) is not None
        return not self._connected

    def _link_up(self):
        # The factory address is static and does not match the home network.
        addressed = self.eeprom[0x33] == b"\x01" or self.eeprom[0x11] != FACTORY[0x11]
        return (self.reset.value and self.config.value and not self._stuck and addressed
                and self.now - self._started >= LINK_SECONDS)

    def _target(self):
        ip = ".".join(str(part) for part in self._active[0x15])
        return ip, int.from_bytes(self._active[0x16], "little")

    # UART.
    @property
    def in_waiting(self):
        return len(self._rx)

    def read(self, count):
        data, self._rx = self._rx[:count], self._rx[count:]
        return data or None

    def write(self, data):
        if self.mute or not self.reset.value or self.now - self._started < BOOT_SECONDS:
            return
        if not self.config.value:
            self._command(bytes(data))
        elif self._active[0x10] == b"\x03":
            if self._link_up():
                self._rx += self.network.udp(*self._target(), bytes(data)) or b""
        elif not self.value:
            self._rx += self.network.tcp(*self._target(), bytes(data)) or b""

    def _command(self, data):
        code, payload = data[2], data[3:]
        if data == b"\x57\xab\x64":
            self._rx += self._ram[0x14]
            return
        if data[:2] != b"\x57\xab" or _PAYLOAD_LENGTHS.get(code) != len(payload):
            self._rx += b"\xee"
            return
        if code == 0x0D:
            self.eeprom = dict(self._ram)
            self.eeprom_writes += 1
            self._saved_at = self.now
        elif code == 0x0E:
            # Observed: applies the settings without touching the EEPROM, but
            # hangs without an answer when DHCP was enabled since the last reset.
            if self._dhcp_command_pending:
                self._stuck = True
                return
            self._active = dict(self._ram)
        else:
            self._ram[code] = payload
            self._dhcp_command_pending |= (code, payload) == (0x33, b"\x01")
        self._rx += b"\xaa"
