# Pimp my lock (42 Le Havre edition)

Configurable lockscreen overlay around `ft_lock`, forked from [jerem-ma/pimp_my_lock](https://github.com/jerem-ma/pimp_my_lock) and rebuilt to work **out of the box on 42 Le Havre workstations** with zero `sudo`, zero `apt`/`pip` installs, and under 50 KB of disk usage.

![output1](https://user-images.githubusercontent.com/59874848/223180930-248129a1-7193-40f1-abc0-7383db35c83b.gif)

## What changed for 42 Le Havre

Upstream `v2` required `mpv`, `pqiv`, `mediainfo`, `wmctrl`, and `xdotool` (none of which are preinstalled on 42 Le Havre), and kept the GNOME lock button extension on 42 Paris's `/sgoinfre`.

This fork replaces all external dependencies with libraries already present on 42 Le Havre Ubuntu 22.04 X11 stations:
- **Zero sudo, zero extra packages**: uses preinstalled `python3`, `GTK3 + Cairo + GdkPixbuf`, `libX11`, `libXfixes`, and `libvlc.so.5` (with automatic fallback to `Tkinter + PIL`, `mpv`, or `cvlc`).
- **Config file**: clean INI file at `~/.config/pimp_my_lock/config.ini` (supports images, animated GIFs, videos, random media folder, position/size, fit mode, opacity, rounded corners, live clock, and custom message).
- **Safe preview mode**: test your layout for 5 seconds with `pimp_my_lock --preview` without locking your screen.
- **Included GNOME Shell 42 extension**: installs `lockscreen@pimpmylock.sh` mirroring 42 Le Havre's `lockscreen@42network.org` (with automatic fallback to `/usr/share/42/ft_lock`).
- **100% click-through & campus-safe**: uses `libXfixes` empty input regions so keyboard/mouse always go straight to `ft_lock`, and removes upstream's synthetic `xdotool click 1` loop so 42's inactivity auto-logout stays untouched.

## Quick install (42 Le Havre)

```bash
git clone https://github.com/Swevvennn/pimp_my_lock.git
cd pimp_my_lock
./install.sh
```

After `./install.sh`, reload GNOME Shell on X11 so it picks up the new top-bar lock button (keeps all your open windows running):
1. Press `Alt + F2`, type `r`, and press `Enter`.
2. Re-run `./install.sh` (or switch the extension manually):
   ```bash
   gnome-extensions enable lockscreen@pimpmylock.sh && gnome-extensions disable lockscreen@42network.org
   ```

## Configure & preview

Open your config file:

```bash
pimp_my_lock --edit
# (or edit ~/.config/pimp_my_lock/config.ini directly)
```

Example `~/.config/pimp_my_lock/config.ini`:

```ini
[media]
path = ~/Pictures/lock.gif
x = center
y = bottom
width = 30%
height = auto
fit = contain
opacity = 1.0
background = transparent
border_radius = 12

[video]
mute = true
volume = 50
loop = true
backend = auto

[clock]
enabled = true
format = %H:%M
date_format = %A %d %B
position = top-right
margin_x = 40
margin_y = 32
font = Sans Bold
size = 56
date_size = 20
color = #FFFFFF
shadow = true

[text]
enabled = true
content = Back in 5 min
position = bottom-center
margin_x = 40
margin_y = 48
font = Sans Bold
size = 24
color = #FFFFFF
shadow = true
```

Preview your config safely for 5 seconds (does **not** lock your screen):

```bash
pimp_my_lock --preview
```

Then lock with the top-bar lock icon or by running:

```bash
pimp_my_lock
```

## CLI usage

All upstream positional arguments still work and override `config.ini` for one-off locks:

```bash
pimp_my_lock                                        # Use ~/.config/pimp_my_lock/config.ini
pimp_my_lock ~/Pictures/cat.gif                     # Center, 30% width, auto height
pimp_my_lock ~/Videos/loop.mp4 center bottom 40%    # Custom x, y, width
pimp_my_lock ~/Pictures/wall.png 0 0 100% 100%      # Fullscreen
pimp_my_lock --preview 3                            # 3-second preview without locking
pimp_my_lock --clock --text "At lunch" --preview    # Quick flag overrides
pimp_my_lock --check                                # Verify libraries, monitor, extension, config
pimp_my_lock --edit                                 # Open config.ini in $EDITOR
```

Supported media formats:
- **Images**: `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.svg`, `.tif`, `.tiff`
- **Animated**: `.gif` (true per-frame timing and alpha transparency)
- **Videos**: `.mp4`, `.mkv`, `.webm`, `.mov`, `.avi`, `.m4v`, `.ogv`
- **Random folder**: set `path = ~/Pictures/lockscreens` to pick a random supported file on every lock

## Tips for `ft_lock`

- If you use a fullscreen (`100% x 100%`) opaque image or video, it draws over `ft_lock`'s password field (you can still type your password and press `Enter` blindly). To keep `ft_lock`'s password prompt visible, either set `opacity = 0.85` or keep your media positioned around the center (e.g. `y = bottom` or `width = 30%`).
- Always test new layouts with `pimp_my_lock --preview` first.

## Uninstall

Restores 42 Le Havre's default `lockscreen@42network.org` button:

```bash
./uninstall.sh          # keeps ~/.config/pimp_my_lock/config.ini
./uninstall.sh --purge  # also removes ~/.config/pimp_my_lock
```

## Credits

Original project by [jerem-ma](https://github.com/jerem-ma/pimp_my_lock) (MIT License).
Adapted for 42 Le Havre by [Swevvennn](https://github.com/Swevvennn).
