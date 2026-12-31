# Working notes

## Goal

Periodic ping to healthchecks.io from a Waveshare RP2040-ETH, so that the mini PC can stay off while
nobody is home. The URL can be changed without rebuilding the firmware.

## Progress

- Done: firmware, configuration, tests on an emulated CH9120, installation on the board, real pings
  accepted by healthchecks.io (2026-12-31).
- Done: power cut test; when the power is back, the ping reports `last start: power on`.
- Done: short power outage test; both notifications arrived, down and up.
- Done: status light on the RGB LED, installed on the board; the pings are still accepted, about 68
  seconds apart (2026-12-31).
- Done: all seven colors confirmed by eye on the board.
- To do: nothing.

## Decision Log

- **CircuitPython.** The board shows up as a USB drive and the configuration is a text file. Rejected:
  MicroPython (editing files requires a tool) and C (requires a rebuild).
- **Raspberry Pi Pico build.** There is none for the RP2040-ETH. In the 11.0.1 sources the flash size is
  detected at startup and the required pins (GP17-GP21) are exposed.
- **Plain HTTP.** The CH9120 has no TLS and healthchecks.io accepts HTTP.
- **DNS in the firmware, over UDP.** The datasheet mentions DNS, but the serial command set does not
  expose it.
- **Chip held in reset between pings.** This avoids endless reconnections to the server, and the chip
  starts from a clean state at every cycle.
- **No writes in steady operation.** Server and port are applied with `0x0E` without `0x0D`. DHCP and
  the serial format are saved to the EEPROM of the CH9120 only when they change: a fingerprint of the
  configuration, stored in the unused "local port" field, tells whether the chip is already set up. The
  check runs at every exchange, so the chip recovers by itself if it loses its settings.
- **Uptime and start cause in the ping body**, read from RAM and registers. The program never writes to
  the flash.
- **New DNS lookup after every network error.** It costs no EEPROM writes.
- **Safe mode protection.** According to the CircuitPython sources, a power flicker during the first
  second after power-on can leave the board stuck in safe mode until someone intervenes.
  `CIRCUITPY_SAFE_MODE_DELAY = 0.0` closes that window; `safemode.py` restarts the board in the other
  cases, after 60 seconds.
- **Board verified from the photos:** Waveshare RP2040-ETH, WCH CH9120 network chip, Winbond flash. The
  markings are visible on the [back](back.jpg). See also the [front](front.jpg).
- **Ping every 60 seconds, retry after 15.** The check is set to Period 1 minute and Grace Time 3
  minutes: two failed attempts in a row must fit within 4 minutes. Measured cycle: about 68 seconds.
- **Program reload after 60 network errors in a row**, about 45-50 minutes. It uses
  `supervisor.reload()` rather than a reset, which would erase the uptime and the start cause.
- **Short power outages reported with `/fail` at power-on**, followed by a regular ping after 60
  seconds. In the healthchecks.io sources every status change produces a notification, so both arrive.
  A power-on is recognized by `POWER_ON` with an uptime below 10 seconds: the cause alone remains
  `POWER_ON` even after a program reload.
- **Status light on the RGB LED (WS2812B, GP25).** The pin comes from the Waveshare demo and schematic;
  `neopixel_write` is built into the firmware, so no library is needed. The color shows the outcome of the
  last ping, because a flash on sending alone would look the same without Internet. It flashes instead of
  staying on: the LED keeps its color without the processor, so a steady light would look healthy after a
  crash. The flashes are driven by `idle()`, which also feeds the watchdog.
- **Light interval and colors in `settings.toml`**, all optional, so that older settings files keep working.
  Colors are names rather than RGB values, which keeps them easy to edit and equally dim.
- **The program stays active when `settings.toml` is invalid**, to flash the error color. Before, it ended.
- **Apache License 2.0.** It allows reuse and requires whoever distributes the project to keep the
  `NOTICE` file, which references this repository. Rejected: MIT, which only preserves the copyright
  notice.
- **External pull requests are open, but only the owner updates `main`.** A GitHub ruleset blocks
  everyone else, including future collaborators. The owner is exempt and commits directly on `main`.

## Behavior measured on the board

- The RGB LED expects red, green, blue. With green first, as in the Waveshare demo, accepted pings
  flashed red.
- `microcontroller.cpu.reset_reason` must be read before enabling the watchdog, which turns `SOFTWARE`
  into `WATCHDOG`. After a program reload the two cannot be told apart; `POWER_ON` is not affected.
- CH9120: a reset within 0.5 s of `0x0D` (save) silently restores the factory settings; from 0.55 s
  onwards the save succeeds. The driver waits 3 s.
- Reading the IP address (`0x61`) does not tell whether DHCP is on.
- `0x0E` without `0x0D` applies the configuration; a reset discards it.
- `0x0E` after `0x33 0x01` (DHCP on) within the same power cycle gets no answer, and the connection does
  not start. A reset is needed between the two.
- The chip emits a `0x00` byte on the serial line at every start.
- When the chip was started directly in data mode with a saved TCP peer, the connection did not come up
  within 12 seconds. Probably a consequence of resetting too soon after the save.

## Open Questions

- **One DNS error with no known cause.** On the first start after a firmware update,
  `no reply from 1.1.1.1:53` for 30 seconds; the next attempt worked normally. One case in more than 30
  exchanges, reproduced neither by interrupting saves nor by forcing new ones. If false alarms appear,
  start here.

## Future proposals

None of these has been implemented. All of them can coexist with the ping: changing server does not wear
the EEPROM, and every exchange takes about 4-8 seconds. Free pins: 0-9, 22, 26-28 (the last three are
also analog).

For alerts: one healthchecks.io check per feature, with `/fail` for an immediate notification.

### By usefulness

1. **Restarting the router with a relay.** If the Internet has been down for 15-20 minutes while the
   power is on, switch the router off and on again. Relay on the low-voltage cable, not on the 230 V
   side; normally closed contact, so that the router stays on if the board fails; a limit on the
   attempts, to avoid restarting it over and over when the fault is on the provider's side. Useful if
   the router has hung before.
2. **Water leak sensor** near the washing machine, the boiler, or the sink. Immediate alert.
3. **Temperature sensor** for a freezing house or a broken freezer. The value can travel in the ping
   text, with the alert on a dedicated check.
4. **Magnetic contact on a door.** Useful as a warning, not a replacement for a burglar alarm.
5. **Turning on the mini PC remotely**, described below.

### Turning on the mini PC remotely (Wake-on-LAN)

The magic packet only works within the local network, so the board acts as a relay:

```
phone --"wake"--> ntfy.sh <--read every 2 minutes-- board --magic packet--> mini PC
```

- Request: the ntfy app, or `curl -d "wake" https://ntfy.sh/<secret-topic>`.
- Read from the board: `GET /<secret-topic>/json?poll=1&since=10m` over plain HTTP.
- Send: UDP broadcast to `255.255.255.255` port 9, 6 `FF` bytes followed by the MAC address 16 times.
- **Tested from the PC:** ntfy.sh accepts reads over HTTP and keeps messages for 12 hours.
- **Not tested:** the broadcast from the board (the CH9120 manual supports it) and Wake-on-LAN on the
  mini PC.
- Security: the topic name acts as a password and travels in clear text. Anyone who discovered it could
  only turn on the mini PC.
- Requirements: wired mini PC, Wake-on-LAN enabled in the BIOS, ErP/Deep Sleep disabled, and on Linux a
  persistent `ethtool -s <interface> wol g`. After a power outage some PCs do not respond until they
  have been turned on once.
- First step: send the magic packet from another PC on the network. If the mini PC does not wake up that
  way, it will not wake up with the board either.
- Alternative to consider first: have the router send the packet through a VPN or remote access, without
  ntfy and without new code.

### Rejected services

- **Pi-hole, VPN, web server:** the CH9120 handles one connection at a time.
- **HTTPS-only services**, such as the Telegram API: the CH9120 has no TLS. Telegram can still be reached
  through the healthchecks.io notifications.

## Handoff

The board is configured and working, with the same `.py` files as `circuitpy/`.

- `circuitpy/settings.toml` is a template. The real settings are in `settings.local.toml`, which git
  ignores because it contains the ping URL.
- To update the program: run the tests, copy the `.py` files to the `CIRCUITPY` drive, and check the
  result on the serial port. Connecting the board to the PC with the network cable plugged in triggers the two
  power outage notifications.
- The emulator in `tests/emulator.py` reproduces the measured behavior, marked "Observed". If the board
  behaves differently, fix the emulator first.
