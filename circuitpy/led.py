"""Status light on the RGB LED of the board.

The light only flashes. The LED keeps its color without the processor, so a
steady light would look healthy even after a crash.
"""

# The states carry the names of their settings.
SENDING = "LED_SENDING"
ACCEPTED = "LED_OK"
FAILED = "LED_FAILED"
REJECTED = "LED_REJECTED"

DEFAULT_COLORS = {SENDING: "blue", ACCEPTED: "green", FAILED: "red", REJECTED: "yellow"}
DEFAULT_INTERVAL = 15

_FLASH_SECONDS = 0.2
_SENDING_INTERVAL = 1

# Red, green, blue: the order observed on the board, although the Waveshare demo
# puts green first. Kept dim on purpose.
_COLORS = {
    "off": b"\x00\x00\x00",
    "red": b"\x20\x00\x00",
    "green": b"\x00\x20\x00",
    "blue": b"\x00\x00\x20",
    "yellow": b"\x20\x14\x00",
    "purple": b"\x20\x00\x20",
    "cyan": b"\x00\x20\x20",
    "white": b"\x20\x20\x20",
}


class StatusLight:
    def __init__(self, write):
        """Create the light. write(color) sends three bytes to the LED."""
        self._write = write
        self.configure(DEFAULT_COLORS, DEFAULT_INTERVAL)
        self.show(SENDING)

    def configure(self, colors, interval):
        """Set the color name of every state and the seconds between flashes."""
        for state, color in colors.items():
            if color not in _COLORS:
                raise ValueError(state + " must be one of: " + ", ".join(sorted(_COLORS)))
        self._colors = colors
        self._interval = interval

    def show(self, state):
        """Flash for a state, starting from the next call to advance()."""
        self._color = _COLORS[self._colors[state]]
        self._period = _SENDING_INTERVAL if state == SENDING else self._interval
        self._lit = False
        self._remaining = 0

    def advance(self, limit):
        """Switch the light when due. Return the seconds to wait, at most limit."""
        if self._remaining <= 0:
            self._lit = not self._lit
            self._write(self._color if self._lit else _COLORS["off"])
            self._remaining = _FLASH_SECONDS if self._lit else self._period - _FLASH_SECONDS
        seconds = min(limit, self._remaining)
        self._remaining -= seconds
        return seconds
