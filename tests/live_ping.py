"""Run the firmware on the PC against the real Internet, for one ping.

Usage: python tests/live_ping.py <ping-url>
"""

import sys

from board_harness import run_board
from networks import RealInternet

if len(sys.argv) != 2:
    sys.exit(__doc__)
output, _ = run_board(RealInternet(), {"PING_URL": sys.argv[1]}, 60)
print(output, end="")
