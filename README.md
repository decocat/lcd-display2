# lcd-display

Glanceable information on a 16x2 character LCD under the monitor, driven by a
Wemos D1 mini over USB serial.

![Changing the volume, then switching apps with the menu keys](docs/demo.webp)

| | |
| --- | --- |
| ![Music app](docs/music.jpg) | ![Claude app](docs/claude.jpg) |
| ![System app](docs/system.jpg) | ![VU meter app](docs/vu.jpg) |

- **Apps** fill the screen, one at a time:
  - `vu`: input level in dBFS and a bar with a peak line, or that the mic is muted
  - `music`: a car stereo with track, time, spectrum and scrolling title
  - `claude`: running Claude Code sessions, with activity, context
    size, output tokens and plan limits. Clawd shows how it goes: a thought bubble
    while thinking, a light bulb while using a tool, a heart when done, sweat when a
    tool fails, the context fills up or the work takes over 10 minutes, and a grumpy
    face when tools keep failing or you leave her waiting for a minute
  - `system`: use, temperature and memory of the CPU and an NVIDIA GPU
  - `clock`: big digits and the date
- **Overlays** cover the app for a few seconds: volume and song changes, sustained high
  CPU or memory use, Claude Code needing you or finishing, and anything sent
  with `lcd-display notify`.

It picks the app by itself: `vu` while an application records the mic, `claude`
while Claude Code works, `music` while something plays, and otherwise the clock.
It also says HELLO and GOOD BYE when it starts and stops,
and around suspending. Switching by hand overrules that for 10 minutes. The order and times are in the
`auto` settings.

The PC does all the drawing. The firmware only forwards bytes to the LCD, so
new apps, overlays and icons never need a reflash.

### Privacy

The `claude` app and overlay read Claude Code's local files: the session list and
transcripts in `~/.claude`, and `~/.claude.json` for the cached plan limits. These
files can contain private data, but only the project name, status, token counts,
limits, current tool call and whether tool calls failed are used. The login tokens in
`~/.claude/.credentials.json` are never read, and the program makes no network
connections. Project names and tool descriptions do appear on the LCD.

## Use

```bash
lcd-display next                 # also: prev, app vu
lcd-display auto                 # back to automatic
lcd-display status
lcd-display notify "Build done" "no errors" --icon info --seconds 5
```

### Menu

Bind six keys to `lcd-display key up`, `down`, `left`, `right`, `ins` and `del`.

| Key | Normally | In the menu |
| --- | --- | --- |
| left, right | previous, next app, or automatic | back, choose |
| up, down | open the menu | move |
| ins | open the menu | choose |
| del | dismiss the overlay, or return to automatic | back |

The menu picks an app, controls the music player, turns overlays on and off
(which is remembered), and turns the backlight off until the next key. It
closes after 10 seconds.

## NixOS

```nix
inputs.lcd-display = {
  url = "github:decocat/lcd-display2";
  inputs.nixpkgs.follows = "nixpkgs";
};
```

```nix
{
  imports = [ inputs.lcd-display.nixosModules.default ];

  services.lcd-display = {
    enable = true;
    settings.song.ignore = [ "firefox" ];
  };
}
```

This installs the command and a systemd user service, which starts with the
graphical session. Your user must be in the `dialout` group. All settings and
their defaults are in [`lcd_display/config.py`](lcd_display/config.py). Logs:
`journalctl --user -u lcd-display -f`.

## Other Linux distributions

You need Python 3.11 or newer, PipeWire with WirePlumber, and `playerctl`.
Only NixOS is tested.

```bash
pipx install git+https://github.com/decocat/lcd-display2
sudo usermod -aG dialout $USER            # `uucp` on Arch; then log in again
```

Settings go in `~/.config/lcd-display/config.toml`. To start it with the
session, save this as `~/.config/systemd/user/lcd-display.service` and run
`systemctl --user enable --now lcd-display`:

```ini
[Unit]
Description=16x2 LCD apps and overlays
PartOf=graphical-session.target
After=graphical-session.target pipewire.service wireplumber.service

[Service]
ExecStart=%h/.local/bin/lcd-display daemon
Restart=on-failure
RestartSec=3

[Install]
WantedBy=graphical-session.target
```

## Development

```bash
nix develop
python -m lcd_display daemon              # stop the service first
python -m unittest discover -s tests      # uses an emulated board
pio run -d firmware -t upload             # flash; stop the service first
```

Without the module, settings are read from `~/.config/lcd-display/config.toml`.

### Icons

An icon is a text file where `#` is a lit pixel, a multiple of 5 pixels wide
and 8 or 16 tall. See [`lcd_display/icons`](lcd_display/icons). Files in
`~/.config/lcd-display/icons/NAME.txt` add to or replace the built-in ones.

The LCD can show 8 different custom characters at once. Each 5x8 block of an
icon is one, and a bar needs up to 2.

### Apps and overlays

- App: subclass `App` and add it to `APPS` in `lcd_display/apps/__init__.py`.
- Overlay: write a `run(config, show)` coroutine, add it to `SOURCES` in
  `lcd_display/overlays/__init__.py`, and give it a config section with `enable`.

## Hardware

- Wemos D1 mini (ESP8266)
- HD44780 16x2 LCD with a PCF8574 I2C backpack
- 100 µF or larger capacitor across the backpack's supply, which keeps the
  backlight stable
- Optionally the printed mount below, two M3 bolts with nuts, and double-sided tape

| Backpack | D1 mini |
| --- | --- |
| VCC | 5V |
| GND | G |
| SDA | D2 |
| SCL | D1 |

Flash the firmware once with `pio run -d firmware -t upload`. The protocol is
described at the top of [`firmware/src/main.cpp`](firmware/src/main.cpp).

The backlight turns off when the service stops, or after 5 seconds without
data from the PC.

### If it does not work

- **Backlight but no text**: turn the contrast screw on the backpack.
- **Nothing at all**: the backpack may use address `0x3F` instead of `0x27`.
  Change `LCD_ADDR` in `firmware/src/main.cpp` and flash again.
- **The port cannot be opened**: find yours in `/dev/serial/by-id/` and set `port`.
- **Wrong characters in Japanese titles**: the LCD has the European character
  ROM. Set `katakana = false`.

### Mount

[`hardware/`](hardware) has the mount that holds the LCD under the monitor, as
[STEP](hardware/mount.step) for printing and as the
[FreeCAD source](hardware/mount.FCStd).

1. Put an M3 bolt through each of the top two holes of the LCD board and the
   matching holes in the mount, and secure it with a nut.
2. Stick the top surface of the mount to the back of the monitor with
   double-sided tape.

The FreeCAD file also contains models of the LCD, the D1 mini and the monitor it
was designed around, so check the fit against your own monitor first.

## License

The code is under the [GNU GPL, version 3](LICENSE). The mount in `hardware/` is
under [CC BY-SA 4.0](hardware/LICENSE).
