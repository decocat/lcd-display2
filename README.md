# lcd-display

Glanceable information on a 16x2 character LCD under the monitor, driven by a
Wemos D1 mini over USB serial.

- **Apps** fill the screen, one at a time:
  - `vu`: input level in dBFS and a bar with a peak line, or that the mic is muted
  - `music`: a car stereo with track, time, spectrum and scrolling title
  - `claude`: running Claude Code sessions, with activity, context
    size, output tokens and plan limits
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
  url = "path:/path/to/lcd-display2";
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

HD44780 16x2 LCD with a PCF8574 I2C backpack at address `0x27`: SDA to D2, SCL
to D1, and power from 5 V. A 100 µF or larger capacitor across the backpack's
supply keeps the backlight stable. The protocol is described at the top of
[`firmware/src/main.cpp`](firmware/src/main.cpp).

The backlight turns off when the service stops, or after 5 seconds without
data from the PC.
