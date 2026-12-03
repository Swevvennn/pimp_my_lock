#!/usr/bin/env python3
"""
pimp_my_lock (42 Le Havre edition)

Configurable X11 lockscreen overlay for 42 workstations running ft_lock.
Supports static images, animated GIFs, videos (libVLC / mpv / cvlc), live clock,
and custom text messages with zero sudo and zero extra packages on 42 Le Havre.
"""

from __future__ import annotations

import argparse
import configparser
import ctypes
import ctypes.util
import dataclasses
import datetime
import fcntl
import math
import os
import random
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Optional, Sequence, Tuple

# Call XInitThreads() before importing GTK or opening any X11 display so
# libVLC video threads and GTK/Xlib calls stay thread-safe.
def _init_x11_threads() -> None:
    if not os.environ.get("DISPLAY"):
        return
    try:
        lib_name = ctypes.util.find_library("X11") or "libX11.so.6"
        ctypes.CDLL(lib_name).XInitThreads()
    except OSError:
        pass


_init_x11_threads()


VERSION = "2.1.0-42lh"
DEFAULT_CONFIG_DIR = Path(
    os.environ.get("XDG_CONFIG_HOME", str(Path.home() / ".config"))
) / "pimp_my_lock"
DEFAULT_CONFIG_PATH = DEFAULT_CONFIG_DIR / "config.ini"

IMAGE_EXTENSIONS = {
    ".png", ".jpg", ".jpeg", ".webp", ".bmp", ".svg", ".tif", ".tiff",
}
ANIMATED_IMAGE_EXTENSIONS = {".gif"}
VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v", ".ogv", ".flv", ".wmv",
}
ALL_MEDIA_EXTENSIONS = IMAGE_EXTENSIONS | ANIMATED_IMAGE_EXTENSIONS | VIDEO_EXTENSIONS

VALID_POSITIONS = {
    "top-left", "top-center", "top-right",
    "center",
    "bottom-left", "bottom-center", "bottom-right",
}
VALID_FITS = {"contain", "cover", "stretch"}
VALID_VIDEO_BACKENDS = {"auto", "libvlc", "mpv", "cvlc"}

DEFAULT_CONFIG_TEXT = """# pimp_my_lock configuration for 42 Le Havre
# Location: ~/.config/pimp_my_lock/config.ini
# After editing, test safely without locking:
#   pimp_my_lock --preview

[media]
# Path to an image (.png, .jpg, .webp, .svg), animated GIF (.gif),
# video (.mp4, .webm, .mkv, .mov), or a folder (picks a random file each lock).
# Supports ~ and $HOME. Leave empty to show only clock/text (or plain ft_lock).
path =

# Overlay position on the primary monitor:
#   x: left, center, right, pixels (e.g. 120), or percent (e.g. 50%)
#   y: top, center, bottom, pixels (e.g. 80), or percent (e.g. 85%)
x = center
y = center

# Overlay size:
#   width / height: pixels (e.g. 480), percent (e.g. 30%, 100%), or auto
#   Tip: keep smaller than 100% or set opacity < 1.0 to keep ft_lock's password prompt visible.
width = 30%
height = auto

# Fit mode for images and GIFs inside width x height: contain, cover, or stretch
fit = contain

# Window opacity from 0.0 (invisible) to 1.0 (opaque). Works on GNOME X11.
opacity = 1.0

# Background behind transparent images/GIFs: transparent or hex color (e.g. #000000)
background = transparent

# Rounded corners in pixels for image/GIF overlays (0 = square corners)
border_radius = 0

[video]
# Mute video audio by default (recommended in 42 clusters)
mute = true
# Volume from 0 to 100 (used only when mute = false)
volume = 50
# Loop video while locked
loop = true
# Video backend: auto, libvlc, mpv, cvlc
backend = auto

[clock]
# Show a live clock overlay on top of the lockscreen
enabled = false
# strftime format for time (e.g. %H:%M or %H:%M:%S)
format = %H:%M
# Optional date line below the clock (e.g. %A %d %B). Leave empty to hide.
date_format =
# Position: top-left, top-center, top-right, center, bottom-left, bottom-center, bottom-right
position = top-right
margin_x = 40
margin_y = 32
font = Sans Bold
size = 56
date_size = 20
color = #FFFFFF
shadow = true

[text]
# Optional custom message on the lockscreen (e.g. "Back in 5 min")
enabled = false
content =
position = bottom-center
margin_x = 40
margin_y = 48
font = Sans Bold
size = 24
color = #FFFFFF
shadow = true

[lock]
# Lock binary launched on 42 workstations
command = /usr/share/42/ft_lock
# X11 window name (substring, case-insensitive) of the locker window
window_name = ft_lock
# Max seconds to wait for ft_lock to appear before aborting the overlay
startup_timeout = 10
# Gently re-raise the overlay above ft_lock every 0.5s (no fake input; preserves 42 auto-logout)
keep_on_top = true
# Short delay (seconds) after ft_lock maps before showing the overlay
delay = 0.15
# Default duration (seconds) for `pimp_my_lock --preview`
preview_seconds = 5
"""


# ---------------------------------------------------------------------------
# Configuration model & parsing
# ---------------------------------------------------------------------------

@dataclasses.dataclass
class MediaConfig:
    path: str = ""
    x: str = "center"
    y: str = "center"
    width: str = "30%"
    height: str = "auto"
    fit: str = "contain"
    opacity: float = 1.0
    background: str = "transparent"
    border_radius: int = 0


@dataclasses.dataclass
class VideoConfig:
    mute: bool = True
    volume: int = 50
    loop: bool = True
    backend: str = "auto"


@dataclasses.dataclass
class ClockConfig:
    enabled: bool = False
    format: str = "%H:%M"
    date_format: str = ""
    position: str = "top-right"
    margin_x: int = 40
    margin_y: int = 32
    font: str = "Sans Bold"
    size: int = 56
    date_size: int = 20
    color: str = "#FFFFFF"
    shadow: bool = True


@dataclasses.dataclass
class TextConfig:
    enabled: bool = False
    content: str = ""
    position: str = "bottom-center"
    margin_x: int = 40
    margin_y: int = 48
    font: str = "Sans Bold"
    size: int = 24
    color: str = "#FFFFFF"
    shadow: bool = True


@dataclasses.dataclass
class LockConfig:
    command: str = "/usr/share/42/ft_lock"
    window_name: str = "ft_lock"
    startup_timeout: float = 10.0
    keep_on_top: bool = True
    delay: float = 0.15
    preview_seconds: float = 5.0


@dataclasses.dataclass
class AppConfig:
    media: MediaConfig = dataclasses.field(default_factory=MediaConfig)
    video: VideoConfig = dataclasses.field(default_factory=VideoConfig)
    clock: ClockConfig = dataclasses.field(default_factory=ClockConfig)
    text: TextConfig = dataclasses.field(default_factory=TextConfig)
    lock: LockConfig = dataclasses.field(default_factory=LockConfig)
    config_path: Path = DEFAULT_CONFIG_PATH


def _parse_bool(raw: str, default: bool) -> bool:
    val = raw.strip().lower()
    if val in {"1", "true", "yes", "on"}:
        return True
    if val in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_int(raw: str, default: int, min_val: Optional[int] = None, max_val: Optional[int] = None) -> int:
    try:
        v = int(raw.strip())
    except (ValueError, TypeError):
        return default
    if min_val is not None:
        v = max(min_val, v)
    if max_val is not None:
        v = min(max_val, v)
    return v


def _parse_float(raw: str, default: float, min_val: Optional[float] = None, max_val: Optional[float] = None) -> float:
    try:
        v = float(raw.strip())
    except (ValueError, TypeError):
        return default
    if min_val is not None:
        v = max(min_val, v)
    if max_val is not None:
        v = min(max_val, v)
    return v


def parse_hex_rgba(color: str) -> Optional[Tuple[float, float, float, float]]:
    """Parse '#RGB', '#RRGGBB', '#RRGGBBAA', or 'transparent' into (r, g, b, a) floats."""
    s = color.strip().lower()
    if not s or s == "transparent" or s == "none":
        return None
    if s.startswith("#"):
        s = s[1:]
    if len(s) == 3 and all(c in "0123456789abcdef" for c in s):
        s = "".join(c * 2 for c in s) + "ff"
    elif len(s) == 6 and all(c in "0123456789abcdef" for c in s):
        s = s + "ff"
    elif len(s) == 8 and all(c in "0123456789abcdef" for c in s):
        pass
    else:
        raise ValueError(f"Invalid hex color: {color!r}")
    r = int(s[0:2], 16) / 255.0
    g = int(s[2:4], 16) / 255.0
    b = int(s[4:6], 16) / 255.0
    a = int(s[6:8], 16) / 255.0
    return (r, g, b, a)


def hex_to_x11_rgb(color: str) -> int:
    try:
        rgba = parse_hex_rgba(color)
    except ValueError:
        return 0x000000
    if rgba is None:
        return 0x000000
    r, g, b, _ = rgba
    return (int(r * 255) << 16) | (int(g * 255) << 8) | int(b * 255)


def load_config(config_path: Path) -> AppConfig:
    cfg = AppConfig(config_path=config_path)
    if not config_path.is_file():
        return cfg

    # interpolation=None allows strftime '%H:%M' in INI without escaping '%%'
    parser = configparser.ConfigParser(interpolation=None)
    parser.read(config_path, encoding="utf-8")

    if parser.has_section("media"):
        m = parser["media"]
        cfg.media.path = m.get("path", cfg.media.path).strip()
        cfg.media.x = m.get("x", cfg.media.x).strip()
        cfg.media.y = m.get("y", cfg.media.y).strip()
        cfg.media.width = m.get("width", cfg.media.width).strip()
        cfg.media.height = m.get("height", cfg.media.height).strip()
        fit = m.get("fit", cfg.media.fit).strip().lower()
        cfg.media.fit = fit if fit in VALID_FITS else "contain"
        cfg.media.opacity = _parse_float(m.get("opacity", str(cfg.media.opacity)), 1.0, 0.0, 1.0)
        cfg.media.background = m.get("background", cfg.media.background).strip()
        cfg.media.border_radius = _parse_int(m.get("border_radius", str(cfg.media.border_radius)), 0, 0, 1000)

    if parser.has_section("video"):
        v = parser["video"]
        cfg.video.mute = _parse_bool(v.get("mute", str(cfg.video.mute)), True)
        cfg.video.volume = _parse_int(v.get("volume", str(cfg.video.volume)), 50, 0, 100)
        cfg.video.loop = _parse_bool(v.get("loop", str(cfg.video.loop)), True)
        backend = v.get("backend", cfg.video.backend).strip().lower()
        cfg.video.backend = backend if backend in VALID_VIDEO_BACKENDS else "auto"

    if parser.has_section("clock"):
        c = parser["clock"]
        cfg.clock.enabled = _parse_bool(c.get("enabled", str(cfg.clock.enabled)), False)
        cfg.clock.format = c.get("format", cfg.clock.format).strip() or "%H:%M"
        cfg.clock.date_format = c.get("date_format", cfg.clock.date_format).strip()
        pos = c.get("position", cfg.clock.position).strip().lower()
        cfg.clock.position = pos if pos in VALID_POSITIONS else "top-right"
        cfg.clock.margin_x = _parse_int(c.get("margin_x", str(cfg.clock.margin_x)), 40, 0, 2000)
        cfg.clock.margin_y = _parse_int(c.get("margin_y", str(cfg.clock.margin_y)), 32, 0, 2000)
        cfg.clock.font = c.get("font", cfg.clock.font).strip() or "Sans Bold"
        cfg.clock.size = _parse_int(c.get("size", str(cfg.clock.size)), 56, 8, 300)
        cfg.clock.date_size = _parse_int(c.get("date_size", str(cfg.clock.date_size)), 20, 8, 200)
        cfg.clock.color = c.get("color", cfg.clock.color).strip() or "#FFFFFF"
        cfg.clock.shadow = _parse_bool(c.get("shadow", str(cfg.clock.shadow)), True)

    if parser.has_section("text"):
        t = parser["text"]
        cfg.text.enabled = _parse_bool(t.get("enabled", str(cfg.text.enabled)), False)
        cfg.text.content = t.get("content", cfg.text.content).strip()
        pos = t.get("position", cfg.text.position).strip().lower()
        cfg.text.position = pos if pos in VALID_POSITIONS else "bottom-center"
        cfg.text.margin_x = _parse_int(t.get("margin_x", str(cfg.text.margin_x)), 40, 0, 2000)
        cfg.text.margin_y = _parse_int(t.get("margin_y", str(cfg.text.margin_y)), 48, 0, 2000)
        cfg.text.font = t.get("font", cfg.text.font).strip() or "Sans Bold"
        cfg.text.size = _parse_int(t.get("size", str(cfg.text.size)), 24, 8, 300)
        cfg.text.color = t.get("color", cfg.text.color).strip() or "#FFFFFF"
        cfg.text.shadow = _parse_bool(t.get("shadow", str(cfg.text.shadow)), True)

    if parser.has_section("lock"):
        lk = parser["lock"]
        cfg.lock.command = lk.get("command", cfg.lock.command).strip() or "/usr/share/42/ft_lock"
        cfg.lock.window_name = lk.get("window_name", cfg.lock.window_name).strip() or "ft_lock"
        cfg.lock.startup_timeout = _parse_float(lk.get("startup_timeout", str(cfg.lock.startup_timeout)), 10.0, 1.0, 60.0)
        cfg.lock.keep_on_top = _parse_bool(lk.get("keep_on_top", str(cfg.lock.keep_on_top)), True)
        cfg.lock.delay = _parse_float(lk.get("delay", str(cfg.lock.delay)), 0.15, 0.0, 5.0)
        cfg.lock.preview_seconds = _parse_float(lk.get("preview_seconds", str(cfg.lock.preview_seconds)), 5.0, 1.0, 120.0)

    return cfg


def init_config_file(config_path: Path, overwrite: bool = False) -> bool:
    """Create default config file if missing (or if overwrite=True). Returns True if written."""
    if config_path.exists() and not overwrite:
        return False
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(DEFAULT_CONFIG_TEXT, encoding="utf-8")
    return True


# ---------------------------------------------------------------------------
# Media resolution & layout geometry
# ---------------------------------------------------------------------------

def resolve_media_path(raw_path: str, base_dir: Optional[Path] = None) -> Optional[Path]:
    """Resolve media file or pick a random supported file from a directory."""
    if not raw_path or not raw_path.strip():
        return None
    expanded = os.path.expandvars(os.path.expanduser(raw_path.strip()))
    candidate = Path(expanded)
    if not candidate.is_absolute() and base_dir is not None:
        rel_candidate = base_dir / candidate
        if rel_candidate.exists():
            candidate = rel_candidate

    if candidate.is_file():
        return candidate

    if candidate.is_dir():
        files = sorted(
            p for p in candidate.iterdir()
            if p.is_file() and not p.name.startswith(".") and p.suffix.lower() in ALL_MEDIA_EXTENSIONS
        )
        if not files:
            raise FileNotFoundError(f"No supported media files found in directory: {candidate}")
        return random.choice(files)

    raise FileNotFoundError(f"Media path not found: {candidate}")


def classify_media(path: Path) -> str:
    ext = path.suffix.lower()
    if ext in VIDEO_EXTENSIONS:
        return "video"
    if ext in ANIMATED_IMAGE_EXTENSIONS:
        return "gif"
    if ext in IMAGE_EXTENSIONS:
        return "image"
    return "video"


def is_valid_size_spec(value: str) -> bool:
    v = value.strip().lower()
    if v in {"", "auto"}:
        return True
    return bool(re.fullmatch(r"\d+(\.\d+)?%?", v))


def is_valid_pos_spec(value: str, axis: str) -> bool:
    v = value.strip().lower()
    keywords = {"left", "center", "right"} if axis == "x" else {"top", "center", "bottom"}
    if v in keywords:
        return True
    return bool(re.fullmatch(r"-?\d+(\.\d+)?%?", v))


def resolve_dimension(spec: str, screen_dim: int) -> Optional[int]:
    v = spec.strip().lower()
    if v in {"", "auto"}:
        return None
    if v.endswith("%"):
        pct = float(v[:-1])
        return max(1, int(round(screen_dim * pct / 100.0)))
    return max(1, int(round(float(v))))


def resolve_position(spec: str, axis: str, screen_origin: int, screen_dim: int, win_dim: int) -> int:
    v = spec.strip().lower()
    if v in {"left", "top"}:
        return screen_origin
    if v == "center":
        return screen_origin + (screen_dim - win_dim) // 2
    if v in {"right", "bottom"}:
        return screen_origin + (screen_dim - win_dim)
    if v.endswith("%"):
        pct = float(v[:-1])
        span = screen_dim - win_dim
        return screen_origin + int(round(span * pct / 100.0))
    return screen_origin + int(round(float(v)))


def compute_geometry(
    monitor: Tuple[int, int, int, int],
    media_size: Optional[Tuple[int, int]],
    x_spec: str,
    y_spec: str,
    w_spec: str,
    h_spec: str,
) -> Tuple[int, int, int, int]:
    """Compute final (x, y, width, height) in screen coordinates."""
    mon_x, mon_y, mon_w, mon_h = monitor
    w = resolve_dimension(w_spec, mon_w)
    h = resolve_dimension(h_spec, mon_h)

    if media_size and media_size[0] > 0 and media_size[1] > 0:
        mw, mh = media_size
    else:
        mw, mh = 16, 9

    if w is None and h is None:
        w = max(1, int(round(mon_w * 0.30)))
        h = max(1, int(round(w * mh / mw)))
    elif w is None and h is not None:
        w = max(1, int(round(h * mw / mh)))
    elif w is not None and h is None:
        h = max(1, int(round(w * mh / mw)))

    assert w is not None and h is not None
    x = resolve_position(x_spec, "x", mon_x, mon_w, w)
    y = resolve_position(y_spec, "y", mon_y, mon_h, h)
    return (x, y, w, h)


def parse_xrandr_output(output: str) -> Optional[Tuple[int, int, int, int]]:
    """Return primary (or first connected) monitor geometry (x, y, w, h) from xrandr."""
    first: Optional[Tuple[int, int, int, int]] = None
    pat = re.compile(r"\bconnected\b(?P<primary>\s+primary)?\s+(?P<w>\d+)x(?P<h>\d+)\+(?P<x>\d+)\+(?P<y>\d+)")
    for line in output.splitlines():
        m = pat.search(line)
        if not m:
            continue
        geom = (int(m.group("x")), int(m.group("y")), int(m.group("w")), int(m.group("h")))
        if m.group("primary"):
            return geom
        if first is None:
            first = geom
    return first


def get_primary_monitor(x11: Optional["X11Helper"] = None) -> Tuple[int, int, int, int]:
    """Detect primary monitor geometry (x, y, width, height)."""
    if shutil.which("xrandr"):
        try:
            res = subprocess.run(
                ["xrandr", "--current"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            geom = parse_xrandr_output(res.stdout)
            if geom:
                return geom
        except (OSError, subprocess.SubprocessError):
            pass

    if x11 is not None:
        size = x11.get_screen_size()
        if size:
            return (0, 0, size[0], size[1])

    if shutil.which("xdpyinfo"):
        try:
            res = subprocess.run(
                ["xdpyinfo"],
                capture_output=True,
                text=True,
                timeout=3,
                check=False,
            )
            m = re.search(r"dimensions:\s+(\d+)x(\d+)\s+pixels", res.stdout)
            if m:
                return (0, 0, int(m.group(1)), int(m.group(2)))
        except (OSError, subprocess.SubprocessError):
            pass

    return (0, 0, 1920, 1080)


def probe_image_size(path: Path) -> Optional[Tuple[int, int]]:
    """Get natural (width, height) of an image or GIF without external CLI tools."""
    try:
        import gi
        gi.require_version("GdkPixbuf", "2.0")
        from gi.repository import GdkPixbuf

        fmt, w, h = GdkPixbuf.Pixbuf.get_file_info(str(path))
        if fmt is not None and w > 0 and h > 0:
            return (int(w), int(h))
    except Exception:
        pass

    try:
        from PIL import Image

        with Image.open(path) as img:
            return (int(img.width), int(img.height))
    except Exception:
        pass

    return None


def probe_video_size_ffprobe(path: Path) -> Optional[Tuple[int, int]]:
    if not shutil.which("ffprobe"):
        return None
    try:
        res = subprocess.run(
            [
                "ffprobe", "-v", "error", "-select_streams", "v:0",
                "-show_entries", "stream=width,height", "-of", "csv=s=x:p=0",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        m = re.search(r"(\d+)x(\d+)", res.stdout)
        if m:
            return (int(m.group(1)), int(m.group(2)))
    except (OSError, subprocess.SubprocessError):
        pass
    return None


# ---------------------------------------------------------------------------
# Pure ctypes X11 + XFixes helper (replaces xdotool + wmctrl with zero deps)
# ---------------------------------------------------------------------------

CW_BACK_PIXEL = 1 << 1
CW_BORDER_PIXEL = 1 << 3
CW_OVERRIDE_REDIRECT = 1 << 9
CW_EVENT_MASK = 1 << 11
INPUT_OUTPUT = 1
COPY_FROM_PARENT = 0
IS_VIEWABLE = 2
PROP_MODE_REPLACE = 0
SHAPE_INPUT = 2


class XSetWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("background_pixmap", ctypes.c_ulong),
        ("background_pixel", ctypes.c_ulong),
        ("border_pixmap", ctypes.c_ulong),
        ("border_pixel", ctypes.c_ulong),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("cursor", ctypes.c_ulong),
    ]


class XWindowAttributes(ctypes.Structure):
    _fields_ = [
        ("x", ctypes.c_int),
        ("y", ctypes.c_int),
        ("width", ctypes.c_int),
        ("height", ctypes.c_int),
        ("border_width", ctypes.c_int),
        ("depth", ctypes.c_int),
        ("visual", ctypes.c_void_p),
        ("root", ctypes.c_ulong),
        ("c_class", ctypes.c_int),
        ("bit_gravity", ctypes.c_int),
        ("win_gravity", ctypes.c_int),
        ("backing_store", ctypes.c_int),
        ("backing_planes", ctypes.c_ulong),
        ("backing_pixel", ctypes.c_ulong),
        ("save_under", ctypes.c_int),
        ("colormap", ctypes.c_ulong),
        ("map_installed", ctypes.c_int),
        ("map_state", ctypes.c_int),
        ("all_event_masks", ctypes.c_long),
        ("your_event_mask", ctypes.c_long),
        ("do_not_propagate_mask", ctypes.c_long),
        ("override_redirect", ctypes.c_int),
        ("screen", ctypes.c_void_p),
    ]


class XClassHint(ctypes.Structure):
    _fields_ = [
        ("res_name", ctypes.c_void_p),
        ("res_class", ctypes.c_void_p),
    ]


XErrorHandlerFunc = ctypes.CFUNCTYPE(ctypes.c_int, ctypes.c_void_p, ctypes.c_void_p)


class X11Helper:
    """Thin ctypes wrapper around libX11 + libXfixes."""

    def __init__(self) -> None:
        x11_name = ctypes.util.find_library("X11") or "libX11.so.6"
        self.lib = ctypes.CDLL(x11_name)
        self._configure_x11_signatures()

        self.xfixes: Optional[ctypes.CDLL] = None
        xfixes_name = ctypes.util.find_library("Xfixes") or "libXfixes.so.3"
        try:
            self.xfixes = ctypes.CDLL(xfixes_name)
            self.xfixes.XFixesCreateRegion.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_int]
            self.xfixes.XFixesCreateRegion.restype = ctypes.c_ulong
            self.xfixes.XFixesSetWindowShapeRegion.argtypes = [
                ctypes.c_void_p, ctypes.c_ulong, ctypes.c_int,
                ctypes.c_int, ctypes.c_int, ctypes.c_ulong,
            ]
            self.xfixes.XFixesSetWindowShapeRegion.restype = None
            self.xfixes.XFixesDestroyRegion.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
            self.xfixes.XFixesDestroyRegion.restype = None
        except OSError:
            self.xfixes = None

        self._last_error = False
        self._error_handler = XErrorHandlerFunc(self._on_x_error)
        self.lib.XSetErrorHandler(self._error_handler)

        self.dpy = self.lib.XOpenDisplay(None)
        if not self.dpy:
            raise RuntimeError("Could not open X11 display (is DISPLAY set and X11 running?)")
        self.screen = self.lib.XDefaultScreen(self.dpy)
        self.root = self.lib.XRootWindow(self.dpy, self.screen)
        self.atom_opacity = self.lib.XInternAtom(self.dpy, b"_NET_WM_WINDOW_OPACITY", 0)
        self.atom_cardinal = self.lib.XInternAtom(self.dpy, b"CARDINAL", 0)
        self.atom_net_wm_name = self.lib.XInternAtom(self.dpy, b"_NET_WM_NAME", 0)
        self.atom_utf8 = self.lib.XInternAtom(self.dpy, b"UTF8_STRING", 0)

    def _on_x_error(self, _dpy: Any, _event: Any) -> int:
        self._last_error = True
        return 0

    def _configure_x11_signatures(self) -> None:
        lib = self.lib
        lib.XSetErrorHandler.argtypes = [XErrorHandlerFunc]
        lib.XSetErrorHandler.restype = ctypes.c_void_p
        lib.XOpenDisplay.argtypes = [ctypes.c_char_p]
        lib.XOpenDisplay.restype = ctypes.c_void_p
        lib.XCloseDisplay.argtypes = [ctypes.c_void_p]
        lib.XCloseDisplay.restype = ctypes.c_int
        lib.XDefaultScreen.argtypes = [ctypes.c_void_p]
        lib.XDefaultScreen.restype = ctypes.c_int
        lib.XRootWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XRootWindow.restype = ctypes.c_ulong
        lib.XDisplayWidth.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XDisplayWidth.restype = ctypes.c_int
        lib.XDisplayHeight.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XDisplayHeight.restype = ctypes.c_int
        lib.XInternAtom.argtypes = [ctypes.c_void_p, ctypes.c_char_p, ctypes.c_int]
        lib.XInternAtom.restype = ctypes.c_ulong
        lib.XCreateWindow.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
            ctypes.c_uint, ctypes.c_int, ctypes.c_uint, ctypes.c_void_p,
            ctypes.c_ulong, ctypes.POINTER(XSetWindowAttributes),
        ]
        lib.XCreateWindow.restype = ctypes.c_ulong
        lib.XDestroyWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XDestroyWindow.restype = ctypes.c_int
        lib.XMapRaised.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XMapRaised.restype = ctypes.c_int
        lib.XRaiseWindow.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        lib.XRaiseWindow.restype = ctypes.c_int
        lib.XMoveResizeWindow.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int, ctypes.c_uint, ctypes.c_uint,
        ]
        lib.XMoveResizeWindow.restype = ctypes.c_int
        lib.XChangeProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_int, ctypes.c_int, ctypes.c_void_p, ctypes.c_int,
        ]
        lib.XChangeProperty.restype = ctypes.c_int
        lib.XGetWindowProperty.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.c_ulong,
            ctypes.c_long, ctypes.c_long, ctypes.c_int, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_int),
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        lib.XGetWindowProperty.restype = ctypes.c_int
        lib.XQueryTree.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong,
            ctypes.POINTER(ctypes.c_ulong), ctypes.POINTER(ctypes.c_ulong),
            ctypes.POINTER(ctypes.POINTER(ctypes.c_ulong)), ctypes.POINTER(ctypes.c_uint),
        ]
        lib.XQueryTree.restype = ctypes.c_int
        lib.XGetWindowAttributes.argtypes = [
            ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XWindowAttributes),
        ]
        lib.XGetWindowAttributes.restype = ctypes.c_int
        lib.XFetchName.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(ctypes.c_void_p)]
        lib.XFetchName.restype = ctypes.c_int
        lib.XGetClassHint.argtypes = [ctypes.c_void_p, ctypes.c_ulong, ctypes.POINTER(XClassHint)]
        lib.XGetClassHint.restype = ctypes.c_int
        lib.XFree.argtypes = [ctypes.c_void_p]
        lib.XFree.restype = ctypes.c_int
        lib.XFlush.argtypes = [ctypes.c_void_p]
        lib.XFlush.restype = ctypes.c_int
        lib.XSync.argtypes = [ctypes.c_void_p, ctypes.c_int]
        lib.XSync.restype = ctypes.c_int

    def close(self) -> None:
        if self.dpy:
            self.lib.XCloseDisplay(self.dpy)
            self.dpy = None

    def get_screen_size(self) -> Optional[Tuple[int, int]]:
        if not self.dpy:
            return None
        w = self.lib.XDisplayWidth(self.dpy, self.screen)
        h = self.lib.XDisplayHeight(self.dpy, self.screen)
        return (int(w), int(h)) if w > 0 and h > 0 else None

    def set_click_through(self, wid: int) -> None:
        if not self.dpy or not self.xfixes or not wid:
            return
        region = self.xfixes.XFixesCreateRegion(self.dpy, None, 0)
        self.xfixes.XFixesSetWindowShapeRegion(self.dpy, wid, SHAPE_INPUT, 0, 0, region)
        self.xfixes.XFixesDestroyRegion(self.dpy, region)
        self.lib.XFlush(self.dpy)

    def set_opacity(self, wid: int, opacity: float) -> None:
        if not self.dpy or not wid:
            return
        clamped = max(0.0, min(1.0, opacity))
        val = ctypes.c_ulong(int(clamped * 0xFFFFFFFF))
        self.lib.XChangeProperty(
            self.dpy, wid, self.atom_opacity, self.atom_cardinal,
            32, PROP_MODE_REPLACE, ctypes.byref(val), 1,
        )
        self.lib.XFlush(self.dpy)

    def create_overlay_window(
        self, x: int, y: int, width: int, height: int, bg_hex: str = "#000000", opacity: float = 1.0
    ) -> int:
        attrs = XSetWindowAttributes()
        attrs.background_pixel = hex_to_x11_rgb(bg_hex)
        attrs.border_pixel = 0
        attrs.override_redirect = 1
        attrs.event_mask = 0
        mask = CW_BACK_PIXEL | CW_BORDER_PIXEL | CW_OVERRIDE_REDIRECT | CW_EVENT_MASK
        wid = self.lib.XCreateWindow(
            self.dpy, self.root,
            int(x), int(y), max(1, int(width)), max(1, int(height)),
            0, COPY_FROM_PARENT, INPUT_OUTPUT, None,
            mask, ctypes.byref(attrs),
        )
        self.set_click_through(wid)
        if opacity < 0.999:
            self.set_opacity(wid, opacity)
        self.lib.XMapRaised(self.dpy, wid)
        self.lib.XSync(self.dpy, 0)
        return int(wid)

    def move_resize(self, wid: int, x: int, y: int, width: int, height: int) -> None:
        if not self.dpy or not wid:
            return
        self.lib.XMoveResizeWindow(self.dpy, wid, int(x), int(y), max(1, int(width)), max(1, int(height)))
        self.lib.XFlush(self.dpy)

    def raise_window(self, wid: int) -> None:
        if not self.dpy or not wid:
            return
        self.lib.XRaiseWindow(self.dpy, wid)
        self.lib.XFlush(self.dpy)

    def destroy_window(self, wid: int) -> None:
        if not self.dpy or not wid:
            return
        self._last_error = False
        self.lib.XDestroyWindow(self.dpy, wid)
        self.lib.XSync(self.dpy, 0)

    def is_window_viewable(self, wid: int) -> bool:
        if not self.dpy or not wid:
            return False
        attrs = XWindowAttributes()
        self._last_error = False
        ok = self.lib.XGetWindowAttributes(self.dpy, wid, ctypes.byref(attrs))
        self.lib.XSync(self.dpy, 0)
        if not ok or self._last_error:
            return False
        return attrs.map_state == IS_VIEWABLE

    def _window_labels(self, wid: int) -> Tuple[str, ...]:
        labels = []
        # WM_NAME
        name_ptr = ctypes.c_void_p()
        self._last_error = False
        if self.lib.XFetchName(self.dpy, wid, ctypes.byref(name_ptr)) and name_ptr.value:
            try:
                labels.append(ctypes.string_at(name_ptr.value).decode("utf-8", errors="replace"))
            finally:
                self.lib.XFree(name_ptr.value)

        # _NET_WM_NAME
        actual_type = ctypes.c_ulong()
        actual_fmt = ctypes.c_int()
        nitems = ctypes.c_ulong()
        bytes_after = ctypes.c_ulong()
        prop_ptr = ctypes.c_void_p()
        res = self.lib.XGetWindowProperty(
            self.dpy, wid, self.atom_net_wm_name, 0, 256, 0, self.atom_utf8,
            ctypes.byref(actual_type), ctypes.byref(actual_fmt),
            ctypes.byref(nitems), ctypes.byref(bytes_after), ctypes.byref(prop_ptr),
        )
        if res == 0 and prop_ptr.value:
            try:
                if nitems.value > 0:
                    labels.append(ctypes.string_at(prop_ptr.value, nitems.value).decode("utf-8", errors="replace"))
            finally:
                self.lib.XFree(prop_ptr.value)

        # WM_CLASS
        hint = XClassHint()
        if self.lib.XGetClassHint(self.dpy, wid, ctypes.byref(hint)):
            if hint.res_name:
                try:
                    labels.append(ctypes.string_at(hint.res_name).decode("utf-8", errors="replace"))
                finally:
                    self.lib.XFree(hint.res_name)
            if hint.res_class:
                try:
                    labels.append(ctypes.string_at(hint.res_class).decode("utf-8", errors="replace"))
                finally:
                    self.lib.XFree(hint.res_class)

        return tuple(labels)

    def list_viewable_top_windows(self) -> set[int]:
        """Return currently viewable direct children of the root window."""
        root_ret = ctypes.c_ulong()
        parent_ret = ctypes.c_ulong()
        children_ptr = ctypes.POINTER(ctypes.c_ulong)()
        nchildren = ctypes.c_uint(0)
        self._last_error = False
        ok = self.lib.XQueryTree(
            self.dpy, self.root,
            ctypes.byref(root_ret), ctypes.byref(parent_ret),
            ctypes.byref(children_ptr), ctypes.byref(nchildren),
        )
        if not ok or self._last_error or nchildren.value == 0:
            if children_ptr:
                self.lib.XFree(children_ptr)
            return set()
        try:
            wids = [int(children_ptr[i]) for i in range(nchildren.value)]
        finally:
            self.lib.XFree(children_ptr)
        return {w for w in wids if self.is_window_viewable(w)}

    def find_new_fullscreen_window(self, before: set[int], min_w: int, min_h: int) -> Optional[int]:
        """Find a newly mapped viewable fullscreen top-level window not present in `before`."""
        current = self.list_viewable_top_windows()
        for wid in current - before:
            attrs = XWindowAttributes()
            self._last_error = False
            ok = self.lib.XGetWindowAttributes(self.dpy, wid, ctypes.byref(attrs))
            self.lib.XSync(self.dpy, 0)
            if ok and not self._last_error and attrs.map_state == IS_VIEWABLE:
                if attrs.width >= min_w - 4 and attrs.height >= min_h - 4:
                    return wid
        return None

    def find_viewable_window(self, needle: str, exclude: Sequence[int] = (), max_depth: int = 3) -> Optional[int]:
        """Find a viewable X11 window whose name or class contains `needle` (case-insensitive)."""
        target = needle.strip().lower()
        excluded = set(exclude)

        def _walk(parent: int, depth: int) -> Optional[int]:
            if depth > max_depth:
                return None
            root_ret = ctypes.c_ulong()
            parent_ret = ctypes.c_ulong()
            children_ptr = ctypes.POINTER(ctypes.c_ulong)()
            nchildren = ctypes.c_uint(0)
            self._last_error = False
            ok = self.lib.XQueryTree(
                self.dpy, parent,
                ctypes.byref(root_ret), ctypes.byref(parent_ret),
                ctypes.byref(children_ptr), ctypes.byref(nchildren),
            )
            if not ok or self._last_error or nchildren.value == 0:
                if children_ptr:
                    self.lib.XFree(children_ptr)
                return None
            try:
                # Scan top-to-bottom in stacking order (last child is topmost)
                wids = [int(children_ptr[i]) for i in range(nchildren.value - 1, -1, -1)]
            finally:
                self.lib.XFree(children_ptr)

            for wid in wids:
                if wid in excluded:
                    continue
                if not self.is_window_viewable(wid):
                    continue
                for label in self._window_labels(wid):
                    if target in label.lower():
                        return wid
                found = _walk(wid, depth + 1)
                if found is not None:
                    return found
            return None

        return _walk(self.root, 0)


# ---------------------------------------------------------------------------
# Pure Cairo drawing helpers (shared by GTK3 runtime and offline tests)
# ---------------------------------------------------------------------------

def add_rounded_rect_path(cr: Any, x: float, y: float, w: float, h: float, radius: float) -> None:
    r = max(0.0, min(float(radius), w / 2.0, h / 2.0))
    if r <= 0.0:
        cr.rectangle(x, y, w, h)
        return
    cr.new_sub_path()
    cr.arc(x + w - r, y + r, r, -math.pi / 2.0, 0.0)
    cr.arc(x + w - r, y + h - r, r, 0.0, math.pi / 2.0)
    cr.arc(x + r, y + h - r, r, math.pi / 2.0, math.pi)
    cr.arc(x + r, y + r, r, math.pi, 3.0 * math.pi / 2.0)
    cr.close_path()


def compute_fit_transform(
    box_w: int, box_h: int, src_w: int, src_h: int, fit: str
) -> Tuple[float, float, float, float]:
    """Return (dx, dy, sx, sy) transform to paint src_w x src_h into box_w x box_h."""
    if src_w <= 0 or src_h <= 0 or box_w <= 0 or box_h <= 0:
        return (0.0, 0.0, 1.0, 1.0)
    if fit == "stretch":
        return (0.0, 0.0, box_w / src_w, box_h / src_h)
    if fit == "cover":
        scale = max(box_w / src_w, box_h / src_h)
    else:
        scale = min(box_w / src_w, box_h / src_h)
    dw = src_w * scale
    dh = src_h * scale
    dx = (box_w - dw) / 2.0
    dy = (box_h - dh) / 2.0
    return (dx, dy, scale, scale)


def compute_anchor_xy(
    position: str,
    screen_w: int,
    screen_h: int,
    item_w: float,
    item_h: float,
    margin_x: int,
    margin_y: int,
) -> Tuple[float, float]:
    parts = position.split("-")
    if position == "center":
        v_align, h_align = "center", "center"
    elif len(parts) == 2:
        v_align, h_align = parts[0], parts[1]
    else:
        v_align, h_align = "top", "right"

    if h_align == "left":
        x = float(margin_x)
    elif h_align == "right":
        x = float(screen_w - margin_x) - item_w
    else:
        x = (screen_w - item_w) / 2.0

    if v_align == "top":
        y = float(margin_y)
    elif v_align == "bottom":
        y = float(screen_h - margin_y) - item_h
    else:
        y = (screen_h - item_h) / 2.0

    return (x, y)


def draw_pixbuf_on_cairo(
    cr: Any,
    box_w: int,
    box_h: int,
    pixbuf: Any,
    fit: str,
    bg_rgba: Optional[Tuple[float, float, float, float]],
    border_radius: int,
    cairo_mod: Any,
    gdk_mod: Any,
) -> None:
    cr.set_operator(cairo_mod.OPERATOR_SOURCE)
    cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
    cr.paint()
    cr.set_operator(cairo_mod.OPERATOR_OVER)

    cr.save()
    add_rounded_rect_path(cr, 0.0, 0.0, float(box_w), float(box_h), float(border_radius))
    cr.clip()

    if bg_rgba is not None:
        cr.set_source_rgba(*bg_rgba)
        cr.paint()

    if pixbuf is not None:
        pw = pixbuf.get_width()
        ph = pixbuf.get_height()
        dx, dy, sx, sy = compute_fit_transform(box_w, box_h, pw, ph, fit)
        cr.save()
        cr.translate(dx, dy)
        cr.scale(sx, sy)
        gdk_mod.cairo_set_source_pixbuf(cr, pixbuf, 0.0, 0.0)
        cr.get_source().set_filter(cairo_mod.FILTER_BILINEAR)
        cr.paint()
        cr.restore()

    cr.restore()


def draw_hud_on_cairo(
    cr: Any,
    width: int,
    height: int,
    clock_cfg: ClockConfig,
    text_cfg: TextConfig,
    cairo_mod: Any,
    pango_mod: Any,
    pangocairo_mod: Any,
    now: Optional[datetime.datetime] = None,
) -> None:
    cr.set_operator(cairo_mod.OPERATOR_SOURCE)
    cr.set_source_rgba(0.0, 0.0, 0.0, 0.0)
    cr.paint()
    cr.set_operator(cairo_mod.OPERATOR_OVER)

    current = now or datetime.datetime.now()

    def _draw_block(
        lines: Sequence[Tuple[str, str, int]],
        position: str,
        margin_x: int,
        margin_y: int,
        color_hex: str,
        shadow: bool,
    ) -> None:
        layouts = []
        total_h = 0.0
        max_w = 0.0
        spacing = 6.0
        for content, font_name, pt_size in lines:
            if not content:
                continue
            layout = pangocairo_mod.create_layout(cr)
            desc = pango_mod.FontDescription.from_string(f"{font_name} {pt_size}")
            layout.set_font_description(desc)
            layout.set_text(content, -1)
            lw, lh = layout.get_pixel_size()
            layouts.append((layout, float(lw), float(lh)))
            max_w = max(max_w, float(lw))
            total_h += float(lh)
        if not layouts:
            return
        total_h += spacing * (len(layouts) - 1)

        base_x, base_y = compute_anchor_xy(position, width, height, max_w, total_h, margin_x, margin_y)
        try:
            rgba = parse_hex_rgba(color_hex) or (1.0, 1.0, 1.0, 1.0)
        except ValueError:
            rgba = (1.0, 1.0, 1.0, 1.0)

        h_align = "center"
        if position.endswith("left"):
            h_align = "left"
        elif position.endswith("right"):
            h_align = "right"

        cur_y = base_y
        for layout, lw, lh in layouts:
            if h_align == "right":
                lx = base_x + (max_w - lw)
            elif h_align == "center":
                lx = base_x + (max_w - lw) / 2.0
            else:
                lx = base_x

            if shadow:
                cr.set_source_rgba(0.0, 0.0, 0.0, 0.65 * rgba[3])
                cr.move_to(lx + 2.0, cur_y + 2.0)
                pangocairo_mod.show_layout(cr, layout)

            cr.set_source_rgba(*rgba)
            cr.move_to(lx, cur_y)
            pangocairo_mod.show_layout(cr, layout)
            cur_y += lh + spacing

    if clock_cfg.enabled:
        lines = [(current.strftime(clock_cfg.format), clock_cfg.font, clock_cfg.size)]
        if clock_cfg.date_format:
            lines.append((current.strftime(clock_cfg.date_format), clock_cfg.font, clock_cfg.date_size))
        _draw_block(
            lines,
            clock_cfg.position,
            clock_cfg.margin_x,
            clock_cfg.margin_y,
            clock_cfg.color,
            clock_cfg.shadow,
        )

    if text_cfg.enabled and text_cfg.content:
        lines = [(line, text_cfg.font, text_cfg.size) for line in text_cfg.content.splitlines()]
        _draw_block(
            lines,
            text_cfg.position,
            text_cfg.margin_x,
            text_cfg.margin_y,
            text_cfg.color,
            text_cfg.shadow,
        )


# ---------------------------------------------------------------------------
# Video player backends (libVLC ctypes primary, mpv/cvlc fallbacks)
# ---------------------------------------------------------------------------

class LibVLCPlayer:
    """Embeds libvlc.so.5 directly inside an X11 override-redirect overlay window."""

    LIBVLC_ENDED = 6

    def __init__(
        self,
        x11: X11Helper,
        media_path: Path,
        geom: Tuple[int, int, int, int],
        monitor: Tuple[int, int, int, int],
        cfg: AppConfig,
    ) -> None:
        lib_name = ctypes.util.find_library("vlc") or "libvlc.so.5"
        self.vlc = ctypes.CDLL(lib_name)
        self._configure_signatures()

        self.x11 = x11
        self.cfg = cfg
        self.monitor = monitor
        self.wid = x11.create_overlay_window(
            geom[0], geom[1], geom[2], geom[3],
            bg_hex=cfg.media.background if cfg.media.background != "transparent" else "#000000",
            opacity=cfg.media.opacity,
        )
        self.aspect_adjusted = (
            cfg.media.width.strip().lower() not in {"", "auto"}
            and cfg.media.height.strip().lower() not in {"", "auto"}
        )

        args = [
            b"--quiet",
            b"--no-video-title-show",
            b"--no-osd",
            b"--no-sub-autodetect-file",
            b"--no-mouse-events",
            b"--no-keyboard-events",
        ]
        if cfg.video.mute:
            args.append(b"--no-audio")

        c_args = (ctypes.c_char_p * len(args))(*args)
        self.inst = self.vlc.libvlc_new(len(args), c_args)
        if not self.inst:
            x11.destroy_window(self.wid)
            raise RuntimeError("Failed to initialize libVLC instance")

        self.media = self.vlc.libvlc_media_new_path(self.inst, str(media_path).encode("utf-8"))
        if not self.media:
            self.vlc.libvlc_release(self.inst)
            x11.destroy_window(self.wid)
            raise RuntimeError(f"libVLC failed to open media: {media_path}")

        if cfg.video.loop:
            self.vlc.libvlc_media_add_option(self.media, b":input-repeat=65535")

        self.mp = self.vlc.libvlc_media_player_new_from_media(self.media)
        if not self.mp:
            self.vlc.libvlc_media_release(self.media)
            self.vlc.libvlc_release(self.inst)
            x11.destroy_window(self.wid)
            raise RuntimeError("Failed to create libVLC media player")

        self.vlc.libvlc_media_player_set_xwindow(self.mp, ctypes.c_uint32(self.wid))
        if cfg.video.mute:
            self.vlc.libvlc_audio_set_mute(self.mp, 1)
        else:
            self.vlc.libvlc_audio_set_mute(self.mp, 0)
            self.vlc.libvlc_audio_set_volume(self.mp, int(cfg.video.volume))

        self.vlc.libvlc_media_player_play(self.mp)

    def _configure_signatures(self) -> None:
        v = self.vlc
        v.libvlc_new.argtypes = [ctypes.c_int, ctypes.POINTER(ctypes.c_char_p)]
        v.libvlc_new.restype = ctypes.c_void_p
        v.libvlc_release.argtypes = [ctypes.c_void_p]
        v.libvlc_release.restype = None
        v.libvlc_media_new_path.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        v.libvlc_media_new_path.restype = ctypes.c_void_p
        v.libvlc_media_add_option.argtypes = [ctypes.c_void_p, ctypes.c_char_p]
        v.libvlc_media_add_option.restype = None
        v.libvlc_media_release.argtypes = [ctypes.c_void_p]
        v.libvlc_media_release.restype = None
        v.libvlc_media_player_new_from_media.argtypes = [ctypes.c_void_p]
        v.libvlc_media_player_new_from_media.restype = ctypes.c_void_p
        v.libvlc_media_player_set_xwindow.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        v.libvlc_media_player_set_xwindow.restype = None
        v.libvlc_media_player_play.argtypes = [ctypes.c_void_p]
        v.libvlc_media_player_play.restype = ctypes.c_int
        v.libvlc_media_player_stop.argtypes = [ctypes.c_void_p]
        v.libvlc_media_player_stop.restype = None
        v.libvlc_media_player_release.argtypes = [ctypes.c_void_p]
        v.libvlc_media_player_release.restype = None
        v.libvlc_media_player_get_state.argtypes = [ctypes.c_void_p]
        v.libvlc_media_player_get_state.restype = ctypes.c_int
        v.libvlc_video_get_size.argtypes = [
            ctypes.c_void_p, ctypes.c_uint,
            ctypes.POINTER(ctypes.c_uint), ctypes.POINTER(ctypes.c_uint),
        ]
        v.libvlc_video_get_size.restype = ctypes.c_int
        v.libvlc_audio_set_mute.argtypes = [ctypes.c_void_p, ctypes.c_int]
        v.libvlc_audio_set_mute.restype = None
        v.libvlc_audio_set_volume.argtypes = [ctypes.c_void_p, ctypes.c_int]
        v.libvlc_audio_set_volume.restype = ctypes.c_int

    def tick(self) -> None:
        if not self.mp:
            return
        if not self.aspect_adjusted:
            vw = ctypes.c_uint(0)
            vh = ctypes.c_uint(0)
            if self.vlc.libvlc_video_get_size(self.mp, 0, ctypes.byref(vw), ctypes.byref(vh)) == 0:
                if vw.value > 0 and vh.value > 0:
                    gx, gy, gw, gh = compute_geometry(
                        self.monitor,
                        (int(vw.value), int(vh.value)),
                        self.cfg.media.x,
                        self.cfg.media.y,
                        self.cfg.media.width,
                        self.cfg.media.height,
                    )
                    self.x11.move_resize(self.wid, gx, gy, gw, gh)
                    self.aspect_adjusted = True

        if self.cfg.video.loop:
            if self.vlc.libvlc_media_player_get_state(self.mp) == self.LIBVLC_ENDED:
                self.vlc.libvlc_media_player_stop(self.mp)
                self.vlc.libvlc_media_player_play(self.mp)

    def raise_window(self) -> None:
        self.x11.raise_window(self.wid)

    def stop(self) -> None:
        if getattr(self, "mp", None):
            self.vlc.libvlc_media_player_stop(self.mp)
            self.vlc.libvlc_media_player_release(self.mp)
            self.mp = None
        if getattr(self, "media", None):
            self.vlc.libvlc_media_release(self.media)
            self.media = None
        if getattr(self, "inst", None):
            self.vlc.libvlc_release(self.inst)
            self.inst = None
        if getattr(self, "wid", 0):
            self.x11.destroy_window(self.wid)
            self.wid = 0


class SubprocessVideoPlayer:
    """Fallback video player using mpv --wid or cvlc --drawable-xid inside our X11 overlay."""

    def __init__(
        self,
        backend: str,
        x11: X11Helper,
        media_path: Path,
        geom: Tuple[int, int, int, int],
        cfg: AppConfig,
    ) -> None:
        self.x11 = x11
        self.wid = x11.create_overlay_window(
            geom[0], geom[1], geom[2], geom[3],
            bg_hex=cfg.media.background if cfg.media.background != "transparent" else "#000000",
            opacity=cfg.media.opacity,
        )
        if backend == "mpv":
            cmd = [
                "mpv", f"--wid={self.wid}", "--no-osc", "--no-osd-bar",
                "--no-input-terminal", "--really-quiet", "--no-border",
                "--keepaspect=yes" if cfg.media.fit != "stretch" else "--keepaspect=no",
            ]
            if cfg.video.loop:
                cmd.append("--loop-file=inf")
            if cfg.video.mute:
                cmd.append("--mute=yes")
            else:
                cmd.append(f"--volume={cfg.video.volume}")
            cmd.append(str(media_path))
        else:
            cmd = [
                "cvlc", "--quiet", "--no-video-title-show", "--no-osd",
                "--no-mouse-events", "--no-keyboard-events",
                f"--drawable-xid={self.wid}",
            ]
            if cfg.video.loop:
                cmd.append("--loop")
            if cfg.video.mute:
                cmd.append("--no-audio")
            cmd.append(str(media_path))

        self.proc = subprocess.Popen(
            cmd,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

    def tick(self) -> None:
        pass

    def raise_window(self) -> None:
        self.x11.raise_window(self.wid)

    def stop(self) -> None:
        if getattr(self, "proc", None) and self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        if getattr(self, "wid", 0):
            self.x11.destroy_window(self.wid)
            self.wid = 0


def start_video_player(
    x11: X11Helper,
    media_path: Path,
    geom: Tuple[int, int, int, int],
    monitor: Tuple[int, int, int, int],
    cfg: AppConfig,
) -> Any:
    backend = cfg.video.backend
    if backend in {"auto", "libvlc"}:
        if ctypes.util.find_library("vlc") or Path("/usr/lib/x86_64-linux-gnu/libvlc.so.5").exists():
            try:
                return LibVLCPlayer(x11, media_path, geom, monitor, cfg)
            except Exception as exc:
                if backend == "libvlc":
                    raise
                print(f"[pimp_my_lock] libVLC unavailable ({exc}), trying fallback...", file=sys.stderr)

    if backend in {"auto", "mpv"} and shutil.which("mpv"):
        return SubprocessVideoPlayer("mpv", x11, media_path, geom, cfg)

    if backend in {"auto", "cvlc"} and shutil.which("cvlc"):
        return SubprocessVideoPlayer("cvlc", x11, media_path, geom, cfg)

    raise RuntimeError(
        "No supported video backend found (need libvlc.so.5, mpv, or cvlc)."
    )


# ---------------------------------------------------------------------------
# GTK3 Image / GIF / HUD Overlays (with Tkinter+PIL fallback)
# ---------------------------------------------------------------------------

def _import_gtk3() -> Optional[Tuple[Any, Any, Any, Any, Any, Any, Any, Any]]:
    try:
        import cairo
        import gi

        gi.require_version("Gtk", "3.0")
        gi.require_version("Gdk", "3.0")
        gi.require_version("GdkPixbuf", "2.0")
        gi.require_version("Pango", "1.0")
        gi.require_version("PangoCairo", "1.0")
        from gi.repository import Gdk, GdkPixbuf, GLib, Gtk, Pango, PangoCairo

        return (Gtk, Gdk, GdkPixbuf, GLib, Pango, PangoCairo, cairo, True)
    except Exception:
        return None


def _build_gtk_media_window(
    gtk_bundle: Tuple[Any, ...],
    x11: X11Helper,
    media_path: Path,
    geom: Tuple[int, int, int, int],
    cfg: AppConfig,
) -> Tuple[Any, Callable[[], int], Callable[[], None]]:
    Gtk, Gdk, GdkPixbuf, GLib, _Pango, _PangoCairo, cairo, _ = gtk_bundle
    gx, gy, gw, gh = geom

    anim = GdkPixbuf.PixbufAnimation.new_from_file(str(media_path))
    is_static = anim.is_static_image()
    anim_iter = None if is_static else anim.get_iter(None)
    current_pixbuf = [anim.get_static_image() if is_static else anim_iter.get_pixbuf()]
    try:
        bg_rgba = parse_hex_rgba(cfg.media.background)
    except ValueError:
        print(f"[pimp_my_lock] Invalid background color {cfg.media.background!r}, using transparent.", file=sys.stderr)
        bg_rgba = None
    timer_id = [None]
    wid_holder = [0]

    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    win.set_decorated(False)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)
    win.set_accept_focus(False)
    win.set_focus_on_map(False)
    win.set_app_paintable(True)
    visual = win.get_screen().get_rgba_visual()
    if visual is not None:
        win.set_visual(visual)
    win.set_default_size(gw, gh)
    win.resize(gw, gh)
    win.move(gx, gy)

    area = Gtk.DrawingArea()
    area.set_size_request(gw, gh)

    def _on_draw(_widget: Any, cr: Any) -> bool:
        draw_pixbuf_on_cairo(
            cr, gw, gh, current_pixbuf[0],
            cfg.media.fit, bg_rgba, cfg.media.border_radius,
            cairo, Gdk,
        )
        return False

    area.connect("draw", _on_draw)
    win.add(area)

    def _on_realize(_widget: Any) -> None:
        gdk_win = win.get_window()
        if gdk_win is None:
            return
        gdk_win.set_override_redirect(True)
        gdk_win.input_shape_combine_region(cairo.Region(), 0, 0)
        gdk_win.move_resize(gx, gy, gw, gh)
        try:
            wid = int(gdk_win.get_xid())
            wid_holder[0] = wid
            x11.set_click_through(wid)
            if cfg.media.opacity < 0.999:
                x11.set_opacity(wid, cfg.media.opacity)
        except Exception:
            pass

    win.connect("realize", _on_realize)
    win.show_all()
    if cfg.media.opacity < 0.999:
        win.set_opacity(cfg.media.opacity)
    gdk_win = win.get_window()
    if gdk_win is not None:
        gdk_win.move_resize(gx, gy, gw, gh)
        gdk_win.raise_()

    if not is_static and anim_iter is not None:
        def _advance_frame() -> bool:
            anim_iter.advance(None)
            current_pixbuf[0] = anim_iter.get_pixbuf()
            area.queue_draw()
            raw_delay = int(anim_iter.get_delay_time())
            if raw_delay < 0:
                timer_id[0] = None
                return False
            delay = max(16, raw_delay)
            timer_id[0] = GLib.timeout_add(delay, _advance_frame)
            return False

        raw_initial = int(anim_iter.get_delay_time())
        if raw_initial >= 0:
            timer_id[0] = GLib.timeout_add(max(16, raw_initial), _advance_frame)

    def _cleanup() -> None:
        if timer_id[0] is not None:
            GLib.source_remove(timer_id[0])
            timer_id[0] = None
        win.destroy()

    return (win, lambda: wid_holder[0], _cleanup)


def _build_gtk_hud_window(
    gtk_bundle: Tuple[Any, ...],
    x11: X11Helper,
    monitor: Tuple[int, int, int, int],
    cfg: AppConfig,
) -> Tuple[Any, Callable[[], int], Callable[[], None]]:
    Gtk, _Gdk, _GdkPixbuf, GLib, Pango, PangoCairo, cairo, _ = gtk_bundle
    mx, my, mw, mh = monitor
    wid_holder = [0]
    timer_id = [None]
    last_stamp = [""]

    win = Gtk.Window(type=Gtk.WindowType.POPUP)
    win.set_decorated(False)
    win.set_skip_taskbar_hint(True)
    win.set_skip_pager_hint(True)
    win.set_accept_focus(False)
    win.set_focus_on_map(False)
    win.set_app_paintable(True)
    visual = win.get_screen().get_rgba_visual()
    if visual is not None:
        win.set_visual(visual)
    win.set_default_size(mw, mh)
    win.resize(mw, mh)
    win.move(mx, my)

    area = Gtk.DrawingArea()
    area.set_size_request(mw, mh)

    def _on_draw(_widget: Any, cr: Any) -> bool:
        draw_hud_on_cairo(cr, mw, mh, cfg.clock, cfg.text, cairo, Pango, PangoCairo)
        return False

    area.connect("draw", _on_draw)
    win.add(area)

    def _on_realize(_widget: Any) -> None:
        gdk_win = win.get_window()
        if gdk_win is None:
            return
        gdk_win.set_override_redirect(True)
        gdk_win.input_shape_combine_region(cairo.Region(), 0, 0)
        gdk_win.move_resize(mx, my, mw, mh)
        try:
            wid = int(gdk_win.get_xid())
            wid_holder[0] = wid
            x11.set_click_through(wid)
        except Exception:
            pass

    win.connect("realize", _on_realize)
    win.show_all()
    gdk_win = win.get_window()
    if gdk_win is not None:
        gdk_win.move_resize(mx, my, mw, mh)
        gdk_win.raise_()

    if cfg.clock.enabled:
        def _tick_clock() -> bool:
            now = datetime.datetime.now()
            stamp = now.strftime(cfg.clock.format) + "|" + (
                now.strftime(cfg.clock.date_format) if cfg.clock.date_format else ""
            )
            if stamp != last_stamp[0]:
                last_stamp[0] = stamp
                area.queue_draw()
            return True

        timer_id[0] = GLib.timeout_add(500, _tick_clock)

    def _cleanup() -> None:
        if timer_id[0] is not None:
            GLib.source_remove(timer_id[0])
            timer_id[0] = None
        win.destroy()

    return (win, lambda: wid_holder[0], _cleanup)


def _run_tk_image_fallback(
    x11: X11Helper,
    media_path: Path,
    geom: Tuple[int, int, int, int],
    cfg: AppConfig,
    is_alive_fn: Callable[[], bool],
) -> None:
    """Fallback image/GIF overlay using Tkinter + Pillow if GTK3 is unavailable."""
    import tkinter as tk
    from PIL import Image, ImageSequence, ImageTk

    gx, gy, gw, gh = geom
    root = tk.Tk()
    root.overrideredirect(True)
    bg = "#000000" if cfg.media.background == "transparent" else cfg.media.background
    root.configure(bg=bg)
    root.geometry(f"{gw}x{gh}+{gx}+{gy}")
    root.attributes("-topmost", True)
    if cfg.media.opacity < 0.999:
        root.attributes("-alpha", cfg.media.opacity)

    img = Image.open(media_path)
    frames = []
    delays = []
    resample = getattr(Image, "Resampling", Image).LANCZOS
    for frame in ImageSequence.Iterator(img):
        rgba = frame.convert("RGBA")
        if cfg.media.fit == "stretch":
            resized = rgba.resize((gw, gh), resample)
        elif cfg.media.fit == "cover":
            scale = max(gw / rgba.width, gh / rgba.height)
            rw, rh = max(1, int(rgba.width * scale)), max(1, int(rgba.height * scale))
            scaled = rgba.resize((rw, rh), resample)
            left = (rw - gw) // 2
            top = (rh - gh) // 2
            resized = scaled.crop((left, top, left + gw, top + gh))
        else:
            scale = min(gw / rgba.width, gh / rgba.height)
            rw, rh = max(1, int(rgba.width * scale)), max(1, int(rgba.height * scale))
            resized = rgba.resize((rw, rh), resample)
        frames.append(ImageTk.PhotoImage(resized))
        delays.append(max(20, int(frame.info.get("duration", 100))))

    label = tk.Label(root, image=frames[0], bg=bg, bd=0, highlightthickness=0)
    label.pack(expand=True, fill="both")
    root.update_idletasks()
    wid = root.winfo_id()
    x11.set_click_through(wid)
    x11.raise_window(wid)

    idx = [0]

    def _animate() -> None:
        if len(frames) > 1:
            idx[0] = (idx[0] + 1) % len(frames)
            label.configure(image=frames[idx[0]])
            root.after(delays[idx[0]], _animate)

    if len(frames) > 1:
        root.after(delays[0], _animate)

    last_raise = [time.monotonic()]

    def _poll() -> None:
        if not is_alive_fn():
            root.quit()
            return
        now = time.monotonic()
        if cfg.lock.keep_on_top and (now - last_raise[0]) >= 0.5:
            x11.raise_window(wid)
            last_raise[0] = now
        root.after(150, _poll)

    root.after(150, _poll)
    try:
        root.mainloop()
    finally:
        root.destroy()


# ---------------------------------------------------------------------------
# Lock launcher & lifecycle orchestrator
# ---------------------------------------------------------------------------

def resolve_lock_command(configured_cmd: str) -> str:
    if os.path.isfile(configured_cmd) and os.access(configured_cmd, os.X_OK):
        return configured_cmd
    found = shutil.which(configured_cmd)
    if found:
        return found
    for fallback in ("/usr/share/42/ft_lock", "/usr/local/bin/ft_lock", "ft_lock"):
        if os.path.isfile(fallback) and os.access(fallback, os.X_OK):
            return fallback
        w = shutil.which(fallback)
        if w:
            return w
    return configured_cmd


def acquire_instance_lock() -> Optional[Any]:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or "/tmp"
    lock_file = Path(runtime_dir) / f"pimp_my_lock_{os.getuid()}.lock"
    try:
        fh = open(lock_file, "w", encoding="utf-8")
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        fh.write(f"{os.getpid()}\n")
        fh.flush()
        return fh
    except OSError:
        return None


def wait_for_lock_window(
    x11: X11Helper,
    window_name: str,
    timeout: float,
    before_wids: Optional[set[int]] = None,
    monitor: Tuple[int, int, int, int] = (0, 0, 1920, 1080),
) -> Optional[int]:
    start = time.monotonic()
    deadline = start + timeout
    while time.monotonic() < deadline:
        wid = x11.find_viewable_window(window_name)
        if wid is not None:
            return wid
        if before_wids is not None and (time.monotonic() - start) >= 1.2:
            fs_wid = x11.find_new_fullscreen_window(before_wids, monitor[2], monitor[3])
            if fs_wid is not None:
                return fs_wid
        time.sleep(0.05)
    return None


def run_overlay(cfg: AppConfig, preview: bool = False, preview_seconds: Optional[float] = None) -> int:
    lock_fh = acquire_instance_lock()
    if lock_fh is None:
        print("[pimp_my_lock] Another instance is already running.", file=sys.stderr)
        return 0

    try:
        media_path = resolve_media_path(cfg.media.path, base_dir=cfg.config_path.parent)
    except FileNotFoundError as exc:
        print(f"[pimp_my_lock] {exc}", file=sys.stderr)
        media_path = None
        if preview:
            return 1

    has_hud = cfg.clock.enabled or (cfg.text.enabled and bool(cfg.text.content))
    if media_path is None and not has_hud:
        if preview:
            print(
                f"[pimp_my_lock] Nothing to display. Set media.path, clock.enabled, or text.enabled in {cfg.config_path}",
                file=sys.stderr,
            )
            return 1
        lock_cmd = resolve_lock_command(cfg.lock.command)
        print(
            f"[pimp_my_lock] No media/clock/text configured in {cfg.config_path}; launching {lock_cmd} directly.",
            file=sys.stderr,
        )
        subprocess.Popen([lock_cmd])
        return 0

    try:
        x11 = X11Helper()
    except Exception as exc:
        print(f"[pimp_my_lock] X11 init failed ({exc})", file=sys.stderr)
        if not preview:
            subprocess.Popen([resolve_lock_command(cfg.lock.command)])
        try:
            lock_fh.close()
        except OSError:
            pass
        return 1 if preview else 0
    try:
        monitor = get_primary_monitor(x11)
        lock_wid: Optional[int] = None

        if not preview:
            before_wids = x11.list_viewable_top_windows()
            lock_cmd = resolve_lock_command(cfg.lock.command)
            try:
                subprocess.Popen([lock_cmd])
            except OSError as exc:
                print(f"[pimp_my_lock] Failed to launch {lock_cmd}: {exc}", file=sys.stderr)
                return 1
            lock_wid = wait_for_lock_window(
                x11, cfg.lock.window_name, cfg.lock.startup_timeout,
                before_wids=before_wids, monitor=monitor,
            )
            if lock_wid is None:
                print(
                    f"[pimp_my_lock] Timed out waiting for window matching '{cfg.lock.window_name}'.",
                    file=sys.stderr,
                )
                return 1
            if cfg.lock.delay > 0:
                time.sleep(cfg.lock.delay)

        duration = preview_seconds if preview_seconds is not None else cfg.lock.preview_seconds
        preview_deadline = time.monotonic() + duration if preview else None

        stop_requested = [False]

        def _handle_sig(_signum: int, _frame: Any) -> None:
            stop_requested[0] = True

        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)

        def _is_alive() -> bool:
            if stop_requested[0]:
                return False
            if preview:
                assert preview_deadline is not None
                return time.monotonic() < preview_deadline
            assert lock_wid is not None
            return x11.is_window_viewable(lock_wid)

        media_kind = classify_media(media_path) if media_path else None
        geom = (0, 0, 1, 1)
        if media_path is not None:
            if media_kind in {"image", "gif"}:
                nat_size = probe_image_size(media_path)
            else:
                nat_size = probe_video_size_ffprobe(media_path)
            geom = compute_geometry(
                monitor, nat_size,
                cfg.media.x, cfg.media.y, cfg.media.width, cfg.media.height,
            )

        gtk_bundle = _import_gtk3()
        need_gtk = (media_kind in {"image", "gif"} and gtk_bundle is not None) or (has_hud and gtk_bundle is not None)

        video_player = None
        gtk_cleanups: list[Callable[[], None]] = []
        gtk_wid_getters: list[Callable[[], int]] = []

        try:
            if media_path is not None and media_kind == "video":
                video_player = start_video_player(x11, media_path, geom, monitor, cfg)

            if media_path is not None and media_kind in {"image", "gif"} and not need_gtk:
                _run_tk_image_fallback(x11, media_path, geom, cfg, _is_alive)
                return 0

            if need_gtk and gtk_bundle is not None:
                Gtk, _Gdk, _GdkPixbuf, GLib, _Pango, _PangoCairo, _cairo, _ = gtk_bundle

                if media_path is not None and media_kind in {"image", "gif"}:
                    _w, get_wid, cleanup = _build_gtk_media_window(gtk_bundle, x11, media_path, geom, cfg)
                    gtk_wid_getters.append(get_wid)
                    gtk_cleanups.append(cleanup)

                if has_hud:
                    _w, get_wid, cleanup = _build_gtk_hud_window(gtk_bundle, x11, monitor, cfg)
                    gtk_wid_getters.append(get_wid)
                    gtk_cleanups.append(cleanup)

                # Ensure initial stacking order: video -> image/gif -> HUD
                if video_player is not None:
                    video_player.raise_window()
                for getter in gtk_wid_getters:
                    w = getter()
                    if w:
                        x11.raise_window(w)

                last_raise = [time.monotonic()]

                def _glib_poll() -> bool:
                    if not _is_alive():
                        Gtk.main_quit()
                        return False
                    if video_player is not None:
                        video_player.tick()
                    now = time.monotonic()
                    if cfg.lock.keep_on_top and (now - last_raise[0]) >= 0.5:
                        if video_player is not None:
                            video_player.raise_window()
                        for getter in gtk_wid_getters:
                            w = getter()
                            if w:
                                x11.raise_window(w)
                        last_raise[0] = now
                    return True

                GLib.timeout_add(150, _glib_poll)
                try:
                    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGINT, lambda: (Gtk.main_quit(), False)[1])
                    GLib.unix_signal_add(GLib.PRIORITY_HIGH, signal.SIGTERM, lambda: (Gtk.main_quit(), False)[1])
                except Exception:
                    pass
                Gtk.main()
            else:
                # Pure video mode without GTK HUD
                last_raise = time.monotonic()
                while _is_alive():
                    if video_player is not None:
                        video_player.tick()
                    now = time.monotonic()
                    if cfg.lock.keep_on_top and (now - last_raise) >= 0.5:
                        if video_player is not None:
                            video_player.raise_window()
                        last_raise = now
                    time.sleep(0.15)
        finally:
            for cleanup in gtk_cleanups:
                try:
                    cleanup()
                except Exception:
                    pass
            if video_player is not None:
                try:
                    video_player.stop()
                except Exception:
                    pass
    finally:
        x11.close()
        try:
            lock_fh.close()
        except OSError:
            pass

    return 0


# ---------------------------------------------------------------------------
# Diagnostics (--check) & CLI
# ---------------------------------------------------------------------------

def run_check(cfg: AppConfig) -> int:
    print(f"pimp_my_lock {VERSION}")
    print(f"Config path     : {cfg.config_path} ({'exists' if cfg.config_path.is_file() else 'not created yet'})")
    print(f"Session         : {os.environ.get('XDG_SESSION_TYPE', 'unknown')} (DISPLAY={os.environ.get('DISPLAY', 'unset')})")

    lock_cmd = resolve_lock_command(cfg.lock.command)
    lock_ok = os.path.isfile(lock_cmd) and os.access(lock_cmd, os.X_OK)
    print(f"Lock binary     : {lock_cmd} ({'OK' if lock_ok else 'NOT FOUND'})")

    x11_so = ctypes.util.find_library("X11")
    xfixes_so = ctypes.util.find_library("Xfixes")
    vlc_so = ctypes.util.find_library("vlc")
    gtk_ok = _import_gtk3() is not None
    print(f"Shared libs     : X11={x11_so or 'NO'} | Xfixes={xfixes_so or 'NO'} | libvlc={vlc_so or 'NO'}")
    print(f"Image/HUD       : GTK3+Cairo={'OK' if gtk_ok else 'NO (will try Tkinter+PIL)'}")
    print(f"Video fallbacks : mpv={'OK' if shutil.which('mpv') else 'NO'} | cvlc={'OK' if shutil.which('cvlc') else 'NO'}")

    if os.environ.get("DISPLAY"):
        try:
            x11 = X11Helper()
            mon = get_primary_monitor(x11)
            x11.close()
            print(f"Primary monitor : {mon[2]}x{mon[3]}+{mon[0]}+{mon[1]}")
        except Exception as exc:
            print(f"Primary monitor : error ({exc})")

    ext_dir = Path.home() / ".local/share/gnome-shell/extensions/lockscreen@pimpmylock.sh"
    print(f"GNOME extension : {'installed' if ext_dir.is_dir() else 'not installed'} ({ext_dir})")

    if cfg.media.path:
        try:
            resolved = resolve_media_path(cfg.media.path, base_dir=cfg.config_path.parent)
            kind = classify_media(resolved) if resolved else "none"
            print(f"Configured media: {resolved} (type={kind})")
        except FileNotFoundError as exc:
            print(f"Configured media: ERROR ({exc})")
    else:
        print("Configured media: (empty)")

    print(f"Clock / Text HUD: clock={'on' if cfg.clock.enabled else 'off'} | text={'on' if cfg.text.enabled and cfg.text.content else 'off'}")
    return 0


def build_arg_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="pimp_my_lock",
        description=(
            "Configurable lockscreen overlay for 42 Le Havre (wraps ft_lock). "
            "Run without arguments to use ~/.config/pimp_my_lock/config.ini, "
            "or pass positional args: <media> [<x> <y> [<width> [<height>]]]."
        ),
    )
    p.add_argument("positional", nargs="*", metavar="ARG", help="[media [x y [width [height]]]]")
    p.add_argument("-c", "--config", type=Path, default=DEFAULT_CONFIG_PATH, help="Path to config.ini")
    p.add_argument("--preview", nargs="?", const=-1.0, type=float, metavar="SECONDS", help="Preview overlay without locking")
    p.add_argument("--check", action="store_true", help="Check workstation dependencies and config")
    p.add_argument("--init-config", action="store_true", help="Create default config.ini if missing")
    p.add_argument("--edit", action="store_true", help="Open config.ini in your editor")
    p.add_argument("--media", help="Override media path or directory")
    p.add_argument("--x", help="Override X position (left, center, right, px, %%)")
    p.add_argument("--y", help="Override Y position (top, center, bottom, px, %%)")
    p.add_argument("--width", help="Override width (px, %%, auto)")
    p.add_argument("--height", help="Override height (px, %%, auto)")
    p.add_argument("--fit", choices=sorted(VALID_FITS), help="Override image/GIF fit mode")
    p.add_argument("--opacity", type=float, help="Override window opacity (0.0 to 1.0)")
    p.add_argument("--clock", action="store_true", help="Force-enable clock overlay")
    p.add_argument("--text", help="Override custom text message and enable text overlay")
    p.add_argument("--version", action="version", version=f"%(prog)s {VERSION}")
    return p


def apply_cli_overrides(cfg: AppConfig, args: argparse.Namespace) -> None:
    pos = args.positional
    if len(pos) == 2:
        raise ValueError("Both x and y must be provided when setting position via positional arguments.")
    if len(pos) > 5:
        raise ValueError("Expected at most 5 positional arguments: <media> [<x> <y> [<width> [<height>]]].")

    if len(pos) >= 1:
        cfg.media.path = pos[0]
    if len(pos) >= 3:
        cfg.media.x = pos[1]
        cfg.media.y = pos[2]
    if len(pos) >= 4:
        cfg.media.width = pos[3]
    if len(pos) >= 5:
        cfg.media.height = pos[4]

    if args.media is not None:
        cfg.media.path = args.media
    if args.x is not None:
        cfg.media.x = args.x
    if args.y is not None:
        cfg.media.y = args.y
    if args.width is not None:
        cfg.media.width = args.width
    if args.height is not None:
        cfg.media.height = args.height
    if args.fit is not None:
        cfg.media.fit = args.fit
    if args.opacity is not None:
        cfg.media.opacity = max(0.0, min(1.0, args.opacity))
    if args.clock:
        cfg.clock.enabled = True
    if args.text is not None:
        cfg.text.enabled = True
        cfg.text.content = args.text

    if not is_valid_pos_spec(cfg.media.x, "x"):
        raise ValueError(f"Invalid x position: {cfg.media.x!r}")
    if not is_valid_pos_spec(cfg.media.y, "y"):
        raise ValueError(f"Invalid y position: {cfg.media.y!r}")
    if not is_valid_size_spec(cfg.media.width):
        raise ValueError(f"Invalid width: {cfg.media.width!r}")
    if not is_valid_size_spec(cfg.media.height):
        raise ValueError(f"Invalid height: {cfg.media.height!r}")


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = build_arg_parser()
    args = parser.parse_args(argv)

    if args.init_config:
        created = init_config_file(args.config, overwrite=False)
        if created:
            print(f"Created config: {args.config}")
        else:
            print(f"Config already exists: {args.config}")
        return 0

    if args.edit:
        init_config_file(args.config, overwrite=False)
        editor = os.environ.get("VISUAL") or os.environ.get("EDITOR") or shutil.which("nano") or shutil.which("vim") or "vi"
        return subprocess.call([editor, str(args.config)])

    cfg = load_config(args.config)
    try:
        apply_cli_overrides(cfg, args)
    except ValueError as exc:
        print(f"[pimp_my_lock] {exc}", file=sys.stderr)
        return 2

    if args.check:
        return run_check(cfg)

    preview = args.preview is not None
    preview_secs = None if (args.preview is None or args.preview < 0) else args.preview
    return run_overlay(cfg, preview=preview, preview_seconds=preview_secs)


if __name__ == "__main__":
    sys.exit(main())
