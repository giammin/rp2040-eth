# rp2040-eth

Home heartbeat: a Waveshare RP2040-ETH board sends a periodic ping to
[healthchecks.io](https://healthchecks.io). When the power or the Internet connection goes down, the
pings stop and healthchecks.io sends a notification.

## Hardware

Waveshare RP2040-ETH: RP2040 microcontroller, WCH CH9120 Ethernet chip, 4 MB flash.

| Front: USB-C, BOOT and RESET buttons, RP2040 | Back: CH9120, flash, pin labels |
|---|---|
| [![Front of the board](front.jpg)](front.jpg) | [![Back of the board](back.jpg)](back.jpg) |

## Installation

The drive letter `E:` and the path `/media/$USER` are examples: replace them with the location of the
drive on your PC. On macOS drives are under `/Volumes`, in Git Bash on Windows `E:` is `/e`.

1. Download the
   [CircuitPython 11.0.1 firmware for Raspberry Pi Pico](https://downloads.circuitpython.org/bin/raspberry_pi_pico/en_US/adafruit-circuitpython-raspberry_pi_pico-en_US-11.0.1.uf2).
   There is no dedicated build for this board.
2. Connect the board to the PC over USB. Hold BOOT and RESET, release RESET first and then BOOT: the
   `RPI-RP2` drive appears.
3. Copy the firmware to `RPI-RP2`. The board restarts and the `CIRCUITPY` drive appears.

   PowerShell:

   ```powershell
   Copy-Item .\adafruit-circuitpython-raspberry_pi_pico-en_US-11.0.1.uf2 E:\
   ```

   Bash:

   ```bash
   cp adafruit-circuitpython-raspberry_pi_pico-en_US-11.0.1.uf2 /media/$USER/RPI-RP2/
   ```

4. Create your personal settings file, which git ignores, and set `PING_URL` in it.

   PowerShell:

   ```powershell
   Copy-Item .\circuitpy\settings.toml .\settings.local.toml
   notepad .\settings.local.toml
   ```

   Bash:

   ```bash
   cp circuitpy/settings.toml settings.local.toml
   nano settings.local.toml
   ```

5. Copy the settings and the program to `CIRCUITPY`.

   PowerShell:

   ```powershell
   Copy-Item .\settings.local.toml E:\settings.toml
   Copy-Item .\circuitpy\*.py E:\
   ```

   Bash:

   ```bash
   cp settings.local.toml /media/$USER/CIRCUITPY/settings.toml
   cp circuitpy/*.py /media/$USER/CIRCUITPY/
   sync
   ```

6. Plug in the network cable. The first ping is sent within about a minute: the
   [status light](#status-light) then flashes green.

To update the program later, repeat only the copy of the `.py` files.

## Changing the URL or the interval

Connect the board to the PC, edit `settings.toml` on the `CIRCUITPY` drive, and save. The program
restarts by itself with the new values.

| Key | Default | Meaning |
|---|---|---|
| `PING_URL` | none | Ping URL, as copied from healthchecks.io |
| `PING_INTERVAL` | `60` | Seconds between pings, 60 or more. Must match the Period of the check |
| `DNS_SERVER` | `1.1.1.1` | DNS server, as an IPv4 address |
| `STATIC_IP`, `SUBNET_MASK`, `GATEWAY` | DHCP | Static address. Set all three |
| `LED_INTERVAL` | `15` | Seconds between two flashes of the status light, 1 or more |
| `LED_SENDING`, `LED_OK`, `LED_FAILED`, `LED_REJECTED` | see below | Colors of the status light |

Do not remove `CIRCUITPY_SAFE_MODE_DELAY`: without it, a power flicker during startup can leave the
board stuck until a manual reset.

## Status light

The RGB LED next to the RESET button flashes with the color of the current state.

| Default color | Key | State |
|---|---|---|
| Blue, every second | `LED_SENDING` | Request in progress, usually for a few seconds |
| Green | `LED_OK` | The last ping was accepted |
| Red | `LED_FAILED` | The last ping failed: cable, router, Internet, or network chip |
| Yellow | `LED_REJECTED` | The last ping was refused, or `settings.toml` has an invalid value |

- The available colors are `red`, `green`, `blue`, `yellow`, `purple`, `cyan`, `white`, and `off`.
- Except while sending, the light flashes every `LED_INTERVAL` seconds, starting as soon as the result is
  known.
- A light that stays on, or stays dark for longer than `LED_INTERVAL`, means that the program is not
  running, unless the color of that state is `off`.
- If a light setting is itself invalid, the default colors and interval are used to report it.

## Ping content

Every ping carries a text such as `uptime 3d 04:05:06, last start: power on`, shown on healthchecks.io
among the events of the check. Once the service is back, it tells what happened:

| Text | Meaning |
|---|---|
| Uptime restarted, `power on` | The power was out |
| Uptime still counting | Only the connection was down |
| `watchdog`, `software` | The board restarted by itself after a hang, or the restart was requested from the PC |
| `reset pin` | RESET button |

Uptime and start cause live in RAM and in a processor register. They are never written to memory
chips.

## Setting up healthchecks.io

- Create a dedicated check, separate from the one of the mini PC.
- Period 1 minute, Grace Time 3 minutes: the notification arrives 3-4 minutes after the outage. The
  margin covers two failed attempts in a row; a shorter grace time increases false alarms.
- Power the board from an outlet that is **not** backed by a UPS, otherwise it cannot detect a power
  outage.

## Short power outages

When the board starts again after a power loss, it immediately reports a failure to healthchecks.io
(`/fail`), and sends the regular ping one minute later. Even an outage of a few seconds therefore
produces two notifications, down and up. If the outage was long and the alert had already been sent,
there is no second one.

- This applies to every power-on: moving the board or connecting it to the PC, with the network cable
  plugged in, also produces the two notifications. Saving `settings.toml` does not.
- A loss of the connection alone, when shorter than 3-4 minutes, produces no notification.

## Troubleshooting

The [status light](#status-light) tells the kind of problem. For the details, connect the board to the PC
and open its serial port at 115200 baud.

- Windows: PuTTY or Thonny, on the COM port of the board. To list the ports in PowerShell:

  ```powershell
  [System.IO.Ports.SerialPort]::GetPortNames()
  ```

- Linux and macOS: `screen`, closed with Ctrl-A followed by K. On macOS the port is
  `/dev/tty.usbmodem*`.

  ```bash
  screen /dev/ttyACM0 115200
  ```

| Message | Likely cause |
|---|---|
| `Ping OK` | Everything works |
| `Ping rejected ... OK (not found)` | Wrong UUID, or the check was deleted |
| `Ping rejected ... invalid url format` | Malformed URL |
| `no reply from 1.1.1.1:53` | No cable, DHCP or Internet, or external DNS servers are blocked: try the IP address of the router as `DNS_SERVER` |
| `no TCP connection to ...` | No Internet, or the server is unreachable |
| `CH9120 did not acknowledge ...` | The network chip does not answer: unplug the power and plug it back in |
| `Error in settings.toml` | Invalid value, described in the message |

After 60 network errors in a row (about 45-50 minutes) the program restarts by itself, without
resetting the uptime.

## Limitations

- The ping travels over HTTP, not HTTPS: the CH9120 has no TLS support. Anyone intercepting the
  traffic could read the UUID and send fake pings.
- The CH9120 talks to one server at a time, and every exchange takes a few seconds.

## Tests

The tests run the real `code.py` against an emulated CH9120. They need Python 3 and no other
dependencies. `live_ping.py` sends one real ping from the PC to the given URL.

PowerShell:

```powershell
python -m unittest discover -s tests
python tests/live_ping.py "https://hc-ping.com/your-uuid-here"
```

Bash:

```bash
python3 -m unittest discover -s tests
python3 tests/live_ping.py "https://hc-ping.com/your-uuid-here"
```

Design decisions, measured chip behavior, and future proposals are in [NOTES.md](NOTES.md).

## License

Licensed under the [Apache License 2.0](LICENSE). You may use, modify, and redistribute this project,
including for commercial purposes. If you distribute it, or a work derived from it, you must include the
license and keep the attribution in the [NOTICE](NOTICE) file, which references this project.
