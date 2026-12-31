"""Driver for the CH9120 UART-to-Ethernet bridge.

The chip handles one TCP or UDP peer at a time. The addressing settings are saved
to its EEPROM only when they change. The peer is applied without saving, so that
changing it does not wear the EEPROM. The two steps need a reset in between:
the apply command hangs when DHCP was enabled since the last reset.

Between exchanges the chip is held in reset, because a TCP client that stays
powered would reconnect to the server endlessly.
"""

from protocol import NetworkError

TCP_CLIENT = 1
UDP_CLIENT = 3
BAUDRATE = 9600  # Fixed by the chip in configuration mode, and ample for a ping.

_POLL_SECONDS = 0.05
_BOOT_SECONDS = 1.0
_ACK_SECONDS = 1.0
_QUERY_SECONDS = 0.2
_SAVE_SECONDS = 3.0  # A reset within about a second restores the factory settings.
_CONNECT_SECONDS = 30.0  # Includes Ethernet negotiation and DHCP.
_TCP_REPLY_SECONDS = 10.0
_UDP_REPLY_SECONDS = 3.0
_UDP_ATTEMPTS = 10  # The first datagrams are lost while DHCP is in progress.


class CH9120:
    def __init__(self, uart, reset, config, tcpcs, idle, static=None):
        """Create the driver.

        reset, config and tcpcs are digital pins, all active low. idle(seconds)
        waits while keeping the watchdog fed. static is None for DHCP, or a
        tuple of (address, subnet mask, gateway), each as four bytes.
        """
        self._uart = uart
        self._reset = reset
        self._config = config
        self._tcpcs = tcpcs
        self._idle = idle
        self._static = static

    def exchange(self, mode, address, port, payload, is_complete=None):
        """Send payload to a peer and return its reply.

        is_complete(data) tells when a TCP reply is over. Without it, the reply
        ends at the first pause, which suits a single datagram.
        """
        try:
            self._select_peer(mode, address, port)
            if mode == TCP_CLIENT:
                self._wait_connected(address, port)
                attempts, seconds = 1, _TCP_REPLY_SECONDS
            else:
                attempts, seconds = _UDP_ATTEMPTS, _UDP_REPLY_SECONDS
            for _ in range(attempts):
                self._read()
                self._uart.write(payload)
                reply = self._receive(seconds, is_complete)
                if reply:
                    return reply
            raise NetworkError("no reply from " + _format_peer(address, port))
        finally:
            self._reset.value = False

    def _enter_configuration(self):
        self._reset.value = False
        self._config.value = False
        self._idle(0.2)
        self._reset.value = True
        self._idle(_BOOT_SECONDS)

    def _addressing(self):
        """Return the settings that belong in the EEPROM, as (code, payload) pairs."""
        settings = [(0x21, BAUDRATE.to_bytes(4, "little")),
                    (0x22, b"\x01\x04\x08")]  # 1 stop bit, no parity, 8 data bits.
        if self._static:
            settings.append((0x33, b"\x00"))
            settings.extend(zip((0x11, 0x12, 0x13), self._static))
        else:
            settings.append((0x33, b"\x01"))  # DHCP.
        return settings

    def _save_addressing_if_changed(self):
        """Save the addressing settings, unless the chip already holds them.

        The chip cannot report whether DHCP is on, so a fingerprint of the
        settings is saved in the local port, which is unused because the driver
        always asks for a random one.
        """
        settings = self._addressing()
        fingerprint = 0
        for code, payload in settings:
            for byte in bytes([code]) + payload:
                fingerprint = (fingerprint * 31 + byte) & 0x7FFF
        marker = (0x8000 | fingerprint).to_bytes(2, "little")  # Never the factory 2000.
        if self._query(0x64) == marker:
            return
        for code, payload in settings:
            self._command(code, payload)
        self._command(0x14, marker)
        self._command(0x0D)  # Save.
        self._idle(_SAVE_SECONDS)
        self._enter_configuration()

    def _select_peer(self, mode, address, port):
        """Point the chip to a peer, without saving, and enter data mode."""
        self._enter_configuration()
        self._save_addressing_if_changed()
        self._command(0x10, bytes([mode]))
        self._command(0x15, address)
        self._command(0x16, port.to_bytes(2, "little"))
        self._command(0x17, b"\x01")  # Random local port.
        self._command(0x0E)  # Apply.
        self._config.value = True

    def _wait_connected(self, address, port):
        for _ in range(int(_CONNECT_SECONDS / _POLL_SECONDS)):
            if not self._tcpcs.value:
                return
            self._idle(_POLL_SECONDS)
        raise NetworkError("no TCP connection to " + _format_peer(address, port))

    def _command(self, code, payload=b""):
        self._read()
        self._uart.write(b"\x57\xab" + bytes([code]) + payload)
        for _ in range(int(_ACK_SECONDS / _POLL_SECONDS)):
            self._idle(_POLL_SECONDS)
            answer = self._read()
            if b"\xaa" in answer:
                return
            if b"\xee" in answer:
                raise NetworkError("CH9120 rejected command 0x%02x" % code)
        raise NetworkError("CH9120 did not acknowledge command 0x%02x" % code)

    def _query(self, code):
        """Read a two-byte setting. A silent chip yields fewer bytes."""
        self._read()
        self._uart.write(b"\x57\xab" + bytes([code]))
        self._idle(_QUERY_SECONDS)
        return self._read()

    def _receive(self, seconds, is_complete):
        data = b""
        for _ in range(int(seconds / _POLL_SECONDS)):
            chunk = self._read()
            data += chunk
            if data and (is_complete(data) if is_complete else not chunk):
                break
            self._idle(_POLL_SECONDS)
        return data

    def _read(self):
        count = self._uart.in_waiting
        return (self._uart.read(count) or b"") if count else b""


def _format_peer(address, port):
    return "%d.%d.%d.%d:%d" % (tuple(address) + (port,))
