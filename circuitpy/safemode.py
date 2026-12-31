"""Restart after a crash instead of waiting in safe mode for a manual reset.

The delay keeps a crash loop from wearing out the EEPROM of the CH9120.
"""

import time

import microcontroller

time.sleep(60)
microcontroller.reset()
