# Pimp my lock (42 Le Havre edition)

Configurable lockscreen overlay around `ft_lock`, forked from [jerem-ma/pimp_my_lock](https://github.com/jerem-ma/pimp_my_lock) and rebuilt to work **out of the box on 42 Le Havre workstations** with zero `sudo`, zero `apt`/`pip` installs, a native GTK3 Settings GUI, a GNOME top-bar widget, and a keyboard shortcut.

![output1](https://user-images.githubusercontent.com/59874848/223180930-248129a1-7193-40f1-abc0-7383db35c83b.gif)

## What changed for 42 Le Havre

Upstream `v2` required `mpv`, `pqiv`, `mediainfo`, `wmctrl`, and `xdotool` (none of which are preinstalled on 42 Le Havre), and kept the GNOME lock button extension on 42 Paris's `/sgoinfre`.

This fork uses only libraries already present on 42 Le Havre Ubuntu 22.04 X11 stations:
- **Zero sudo, zero extra packages**: uses preinstalled `python3`, `GTK3 + Cairo + GdkPixbuf`, `libX11`, `libXfixes`, and `libvlc.so.5` (with automatic fallback to `Tkinter + PIL`, `mpv`, or `cvlc`).
- **Zero-CLI daily use**:
  - **GNOME top-bar widget** (`lockscreen@pimpmylock.sh`): **Left-click** locks immediately, **Middle-click** runs a 5-second preview, **Right-click** opens a menu (Lock, Preview, Idle Screen, Settings GUI, Open `config.ini`, Plain `ft_lock`).
  - **Fullscreen Idle Screen** (`pimp_my_lock --idle`): built for dual-screen laptop-on-HDMI workflows at 42. Keeps the desktop awake via standard GNOME (`org.gnome.SessionManager.Inhibit`), freedesktop (`org.freedesktop.ScreenSaver.Inhibit`), and X11 (`XResetScreenSaver`) inhibitors (with `gnome-session-inhibit`/`systemd-inhibit` fallback), hides the cursor, and exclusively grabs all keyboard & mouse input so accidental bumps never touch your open apps, leaving only `Ctrl+C` to exit cleanly. Displays a clear pre-launch notice and confirmation prompt (terminal `[y/N]` or GTK3 dialog) explaining how to stop the program with `Ctrl+C`, keeping the idle screen itself clean with no bottom bar.
  - **Native GTK3 Settings GUI** (`pimp_my_lock --gui` or **"Pimp My Lock Settings"** in GNOME Activities): pick an image/GIF/video/folder, switch between Fullscreen / Centered / Bottom Sticker / Clock Only presets, drag opacity, configure clock, text, idle screen, and shortcut, and preview with one click.
  - **GNOME keyboard shortcut**: binds `Super + L` automatically (customizable in the Settings GUI or via `--keybind`).
- **Config file**: clean INI file at `~/.config/pimp_my_lock/config.ini` kept in sync with the Settings GUI.
- **100% click-through & campus-safe**: uses `libXfixes` empty input regions so keyboard/mouse always go straight to `ft_lock`, and removes upstream's synthetic `xdotool click 1` loop so 42's inactivity auto-logout stays untouched.

## Quick install (42 Le Havre)

```bash
git clone https://github.com/Swevvennn/pimp_my_lock.git
cd pimp_my_lock
./install.sh
```

To use a different shortcut instead of `Super + L` (or skip the shortcut):

```bash
./install.sh --keybind '<Primary><Alt>l'
./install.sh --no-keybind
```

After `./install.sh`, reload GNOME Shell on X11 so it picks up the top-bar widget (keeps all open windows running):
1. Press `Alt + F2`, type `r`, and press `Enter`.
2. Re-run `./install.sh` (or run `gnome-extensions enable lockscreen@pimpmylock.sh && gnome-extensions disable lockscreen@42network.org`).

## Using without CLI

- **Lock**: left-click the lock icon in the top bar, or press `Super + L`.
- **Preview (without locking)**: middle-click the top-bar lock icon, or right-click -> **Preview Lockscreen**.
- **Idle Screen (HDMI dual-screen mode)**: right-click the top-bar lock icon -> **Idle Screen (Ctrl+C to exit)**, or run `pimp_my_lock --idle`. Confirm the prompt (which reminds you how to stop the program), and press `Ctrl+C` at any time to exit and restore keyboard/mouse immediately.
- **Configure**: right-click the top-bar lock icon -> **Settings...**, or press `Super` and open **Pimp My Lock Settings**.
- **Fullscreen wallpaper**: in Settings -> **Media**, click the **Fullscreen** preset (`x = 0`, `y = 0`, `width = 100%`, `height = 100%`, `fit = cover`), pick your image/GIF/video, click **Preview**, then **Save**.

## CLI usage

All CLI flags and upstream positional arguments work alongside the GUI and override `config.ini` for one-off locks:

```bash
pimp_my_lock                                        # Lock using ~/.config/pimp_my_lock/config.ini
pimp_my_lock --idle                                 # Fullscreen idle screen (confirms first; Ctrl+C to exit)
pimp_my_lock --idle --yes                           # Start idle screen immediately without confirmation
pimp_my_lock --idle --text "Laptop on HDMI"         # Idle screen with custom status label (standalone mode)
pimp_my_lock --idle --no-idle-media                 # Minimal dark idle screen (clock + elapsed timer only)
pimp_my_lock --edit                                 # Edit ~/.config/pimp_my_lock/config.ini in $EDITOR
pimp_my_lock --preview [seconds]                    # Preview without locking (default 5s)
pimp_my_lock --gui                                  # Open GTK3 Settings window
pimp_my_lock ~/Pictures/wall.png 0 0 100% 100%      # One-off fullscreen lock via CLI
pimp_my_lock ~/Pictures/cat.gif center bottom 30%   # One-off positioned overlay
pimp_my_lock --clock --text "At lunch" --preview    # Quick flag overrides
pimp_my_lock --set-keybind '<Primary><Alt>l'        # Change GNOME shortcut
pimp_my_lock --check                                # Verify libraries, monitor, widget, shortcut, config
```

Supported media formats:
- **Images**: `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.svg`, `.tif`, `.tiff`
- **Animated**: `.gif` (true per-frame timing and alpha transparency)
- **Videos**: `.mp4`, `.mkv`, `.webm`, `.mov`, `.avi`, `.m4v`, `.ogv`
- **Random folder**: choose a folder to pick a random supported file on every lock

## Tips for `ft_lock`

- A fullscreen (`100% x 100%`) opaque image or video draws over `ft_lock`'s password box (you can still type your password and press `Enter` to unlock). Lower **Opacity** (e.g. `0.85`) or use a smaller overlay if you want to see `ft_lock`'s password field.
- Always test new layouts with **Preview** first.

## Uninstall

Restores 42 Le Havre's default `lockscreen@42network.org` button and GNOME screensaver shortcut:

```bash
./uninstall.sh          # keeps ~/.config/pimp_my_lock/config.ini
./uninstall.sh --purge  # also removes ~/.config/pimp_my_lock
```

## Credits

Original project by [jerem-ma](https://github.com/jerem-ma/pimp_my_lock) (MIT License).
Adapted for 42 Le Havre by [Swevvennn](https://github.com/Swevvennn).
