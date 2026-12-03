#!/usr/bin/env python3
"""Automated tests for pimp_my_lock (42 Le Havre edition)."""

from __future__ import annotations

import datetime
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC_PATH = ROOT / "src" / "pimp_my_lock.py"

spec = importlib.util.spec_from_file_location("pimp_my_lock", SRC_PATH)
assert spec is not None and spec.loader is not None
pml = importlib.util.module_from_spec(spec)
sys.modules["pimp_my_lock"] = pml
spec.loader.exec_module(pml)


class TestConfigAndParsing(unittest.TestCase):
    def test_default_config_parses_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.ini"
            created = pml.init_config_file(cfg_path)
            self.assertTrue(created)
            self.assertFalse(pml.init_config_file(cfg_path))
            cfg = pml.load_config(cfg_path)
            self.assertEqual(cfg.media.x, "center")
            self.assertEqual(cfg.media.y, "center")
            self.assertEqual(cfg.media.width, "30%")
            self.assertEqual(cfg.media.height, "auto")
            self.assertEqual(cfg.media.fit, "contain")
            self.assertEqual(cfg.clock.format, "%H:%M")
            self.assertEqual(cfg.lock.command, "/usr/share/42/ft_lock")
            self.assertTrue(cfg.video.mute)
            self.assertTrue(cfg.lock.keep_on_top)

    def test_custom_config_with_strftime_percent(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.ini"
            cfg_path.write_text(
                """
[media]
path = ~/Pictures/test.gif
x = right
y = bottom
width = 40%
height = 200
fit = cover
opacity = 0.75
background = #112233
border_radius = 16

[video]
mute = false
volume = 80
loop = false
backend = libvlc

[clock]
enabled = true
format = %H:%M:%S
date_format = %Y-%m-%d
position = top-left
size = 64

[text]
enabled = true
content = Back in 5 min
position = bottom-center

[lock]
preview_seconds = 3
""",
                encoding="utf-8",
            )
            cfg = pml.load_config(cfg_path)
            self.assertEqual(cfg.media.fit, "cover")
            self.assertAlmostEqual(cfg.media.opacity, 0.75)
            self.assertEqual(cfg.media.border_radius, 16)
            self.assertFalse(cfg.video.mute)
            self.assertEqual(cfg.video.volume, 80)
            self.assertFalse(cfg.video.loop)
            self.assertEqual(cfg.video.backend, "libvlc")
            self.assertTrue(cfg.clock.enabled)
            self.assertEqual(cfg.clock.format, "%H:%M:%S")
            self.assertEqual(cfg.clock.date_format, "%Y-%m-%d")
            self.assertEqual(cfg.clock.position, "top-left")
            self.assertTrue(cfg.text.enabled)
            self.assertEqual(cfg.text.content, "Back in 5 min")
            self.assertEqual(cfg.lock.preview_seconds, 3.0)

    def test_hex_color_parsing(self) -> None:
        self.assertIsNone(pml.parse_hex_rgba("transparent"))
        self.assertIsNone(pml.parse_hex_rgba(""))
        r, g, b, a = pml.parse_hex_rgba("#ff8000")
        self.assertAlmostEqual(r, 1.0)
        self.assertAlmostEqual(g, 128 / 255.0)
        self.assertAlmostEqual(b, 0.0)
        self.assertAlmostEqual(a, 1.0)
        r, g, b, a = pml.parse_hex_rgba("#0f0")
        self.assertEqual((r, g, b, a), (0.0, 1.0, 0.0, 1.0))
        with self.assertRaises(ValueError):
            pml.parse_hex_rgba("notacolor")

    def test_save_config_round_trip(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "config.ini"
            orig = pml.AppConfig(config_path=cfg_path)
            orig.media.path = "~/Pictures/wall.png"
            orig.media.x = "0"
            orig.media.y = "0"
            orig.media.width = "100%"
            orig.media.height = "100%"
            orig.media.fit = "cover"
            orig.media.opacity = 0.85
            orig.media.background = "#102030"
            orig.media.border_radius = 14
            orig.video.mute = False
            orig.video.volume = 65
            orig.clock.enabled = True
            orig.clock.format = "%H:%M:%S"
            orig.text.enabled = True
            orig.text.content = "mosmond@42lh"
            pml.save_config(orig, cfg_path)

            loaded = pml.load_config(cfg_path)
            self.assertEqual(loaded.media.path, "~/Pictures/wall.png")
            self.assertEqual((loaded.media.width, loaded.media.height, loaded.media.fit), ("100%", "100%", "cover"))
            self.assertAlmostEqual(loaded.media.opacity, 0.85)
            self.assertEqual(loaded.media.background, "#102030")
            self.assertEqual(loaded.media.border_radius, 14)
            self.assertFalse(loaded.video.mute)
            self.assertEqual(loaded.video.volume, 65)
            self.assertTrue(loaded.clock.enabled)
            self.assertEqual(loaded.clock.format, "%H:%M:%S")
            self.assertTrue(loaded.text.enabled)
            self.assertEqual(loaded.text.content, "mosmond@42lh")

    def test_gvariant_list_helpers(self) -> None:
        self.assertEqual(pml.parse_gvariant_str_list("@as []"), [])
        self.assertEqual(pml.parse_gvariant_str_list("[]"), [])
        self.assertEqual(
            pml.parse_gvariant_str_list("['/org/gnome/custom0/', '/org/gnome/pimp-my-lock/']"),
            ["/org/gnome/custom0/", "/org/gnome/pimp-my-lock/"],
        )
        self.assertEqual(pml.format_gvariant_str_list([]), "@as []")
        self.assertEqual(
            pml.format_gvariant_str_list(["/a/", "/b/"]),
            "['/a/', '/b/']",
        )

    def test_xrandr_parsing(self) -> None:
        sample = """
Screen 0: minimum 320 x 200, current 3840 x 1080, maximum 16384 x 16384
DP-1 connected 1920x1080+1920+0 (normal left inverted right x axis y axis) 527mm x 296mm
HDMI-1-2 connected primary 1920x1080+0+0 (normal left inverted right x axis y axis) 598mm x 336mm
   1920x1080     60.00 +  60.00*
"""
        self.assertEqual(pml.parse_xrandr_output(sample), (0, 0, 1920, 1080))
        non_primary = "HDMI-1 connected 2560x1440+100+50\n"
        self.assertEqual(pml.parse_xrandr_output(non_primary), (100, 50, 2560, 1440))


class TestGeometryAndMedia(unittest.TestCase):
    def test_compute_geometry_aspect_ratio_and_keywords(self) -> None:
        mon = (0, 0, 1920, 1080)
        # 50% width of 1920 = 960, 16:9 media -> height = 540, centered -> (480, 270)
        self.assertEqual(
            pml.compute_geometry(mon, (1600, 900), "center", "center", "50%", "auto"),
            (480, 270, 960, 540),
        )
        # right / bottom alignment
        self.assertEqual(
            pml.compute_geometry(mon, (100, 100), "right", "bottom", "200", "200"),
            (1720, 880, 200, 200),
        )
        # multi-monitor offset
        mon2 = (1920, 0, 1920, 1080)
        self.assertEqual(
            pml.compute_geometry(mon2, (1920, 1080), "left", "top", "100%", "100%"),
            (1920, 0, 1920, 1080),
        )

    def test_fit_transforms(self) -> None:
        # 200x100 image in 200x200 box
        self.assertEqual(pml.compute_fit_transform(200, 200, 200, 100, "contain"), (0.0, 50.0, 1.0, 1.0))
        self.assertEqual(pml.compute_fit_transform(200, 200, 200, 100, "cover"), (-100.0, 0.0, 2.0, 2.0))
        self.assertEqual(pml.compute_fit_transform(200, 200, 200, 100, "stretch"), (0.0, 0.0, 1.0, 2.0))

    def test_directory_media_resolution(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            (d / "notes.txt").write_text("ignore", encoding="utf-8")
            (d / ".hidden.png").write_bytes(b"ignore")
            img = d / "sample.png"
            img.write_bytes(b"fake")
            resolved = pml.resolve_media_path(str(d))
            self.assertEqual(resolved, img)
            self.assertEqual(pml.classify_media(img), "image")
            self.assertEqual(pml.classify_media(Path("anim.GIF")), "gif")
            self.assertEqual(pml.classify_media(Path("clip.mp4")), "video")

    def test_cli_overrides_and_validation(self) -> None:
        parser = pml.build_arg_parser()
        args = parser.parse_args(["movie.mp4", "left", "bottom", "40%", "auto", "--clock", "--text", "AFK"])
        cfg = pml.AppConfig()
        pml.apply_cli_overrides(cfg, args)
        self.assertEqual(cfg.media.path, "movie.mp4")
        self.assertEqual(cfg.media.x, "left")
        self.assertEqual(cfg.media.y, "bottom")
        self.assertEqual(cfg.media.width, "40%")
        self.assertEqual(cfg.media.height, "auto")
        self.assertTrue(cfg.clock.enabled)
        self.assertTrue(cfg.text.enabled)
        self.assertEqual(cfg.text.content, "AFK")

        bad = parser.parse_args(["movie.mp4", "center"])
        with self.assertRaises(ValueError):
            pml.apply_cli_overrides(pml.AppConfig(), bad)


class TestCairoRendering(unittest.TestCase):
    def test_offscreen_pixbuf_and_hud_render(self) -> None:
        bundle = pml._import_gtk3()
        if bundle is None:
            self.skipTest("GTK3/Cairo not installed in test environment")
        _Gtk, Gdk, GdkPixbuf, _GLib, Pango, PangoCairo, cairo, _ = bundle

        # Create a 64x32 solid blue pixbuf and render it with rounded corners + HUD
        pb = GdkPixbuf.Pixbuf.new(GdkPixbuf.Colorspace.RGB, True, 8, 64, 32)
        pb.fill(0x2266CCFF)

        surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 320, 180)
        cr = cairo.Context(surf)
        pml.draw_pixbuf_on_cairo(
            cr, 320, 180, pb, "contain", (0.1, 0.1, 0.1, 1.0), 12, cairo, Gdk
        )
        # Center pixel should be non-zero
        data = bytes(surf.get_data())
        self.assertTrue(any(b != 0 for b in data))

        hud_surf = cairo.ImageSurface(cairo.FORMAT_ARGB32, 640, 360)
        hud_cr = cairo.Context(hud_surf)
        clock_cfg = pml.ClockConfig(enabled=True, format="%H:%M", date_format="%Y-%m-%d", position="top-right")
        text_cfg = pml.TextConfig(enabled=True, content="mosmond@42lh", position="bottom-center")
        pml.draw_hud_on_cairo(
            hud_cr, 640, 360, clock_cfg, text_cfg,
            cairo, Pango, PangoCairo,
            now=datetime.datetime(2026, 12, 3, 16, 15, 0),
        )
        hud_data = bytes(hud_surf.get_data())
        self.assertTrue(any(b != 0 for b in hud_data))


if __name__ == "__main__":
    unittest.main()
