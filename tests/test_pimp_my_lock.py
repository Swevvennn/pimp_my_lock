#!/usr/bin/env python3
"""Automated tests for pimp_my_lock (42 Le Havre edition)."""

from __future__ import annotations

import ctypes
import datetime
import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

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
            self.assertEqual(cfg.idle.background, "#0B0D12")
            self.assertTrue(cfg.idle.show_media)
            self.assertTrue(cfg.idle.show_clock)
            self.assertEqual(cfg.idle.message, "Idle mode active")
            self.assertTrue(cfg.idle.show_elapsed)
            self.assertEqual(cfg.idle.keep_awake_interval, 30)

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

[idle]
show_hint = true
message = Old config test
""",
                encoding="utf-8",
            )
            cfg = pml.load_config(cfg_path)
            self.assertEqual(cfg.idle.message, "Old config test")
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
            orig.idle.background = "#121620"
            orig.idle.show_media = False
            orig.idle.show_clock = True
            orig.idle.message = "Laptop on HDMI"
            orig.idle.show_elapsed = True
            orig.idle.keep_awake_interval = 45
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
            self.assertEqual(loaded.idle.background, "#121620")
            self.assertFalse(loaded.idle.show_media)
            self.assertTrue(loaded.idle.show_clock)
            self.assertEqual(loaded.idle.message, "Laptop on HDMI")
            self.assertTrue(loaded.idle.show_elapsed)
            self.assertEqual(loaded.idle.keep_awake_interval, 45)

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

    def test_idle_cli_overrides(self) -> None:
        parser = pml.build_arg_parser()
        args = parser.parse_args([
            "--idle", "-y", "--text", "Laptop on HDMI", "--idle-bg", "#090B10", "--no-idle-media",
        ])
        cfg = pml.AppConfig()
        pml.apply_cli_overrides(cfg, args)
        self.assertTrue(args.idle)
        self.assertTrue(args.yes)
        self.assertEqual(cfg.idle.message, "Laptop on HDMI")
        self.assertEqual(cfg.idle.background, "#090B10")
        self.assertFalse(cfg.idle.show_media)

        explicit_msg = parser.parse_args(["--idle", "--text", "Lock msg", "--idle-message", "HDMI mode"])
        cfg2 = pml.AppConfig()
        pml.apply_cli_overrides(cfg2, explicit_msg)
        self.assertEqual(cfg2.idle.message, "HDMI mode")

        bad_bg = parser.parse_args(["--idle", "--idle-bg", "notacolor"])
        with self.assertRaises(ValueError):
            pml.apply_cli_overrides(pml.AppConfig(), bad_bg)

        self.assertEqual(pml.main(["--idle", "--preview"]), 2)


class TestIdleModeEngine(unittest.TestCase):
    def test_format_elapsed(self) -> None:
        self.assertEqual(pml.format_elapsed(-5), "00:00:00")
        self.assertEqual(pml.format_elapsed(0), "00:00:00")
        self.assertEqual(pml.format_elapsed(59.9), "00:00:59")
        self.assertEqual(pml.format_elapsed(60), "00:01:00")
        self.assertEqual(pml.format_elapsed(3661), "01:01:01")

    def test_ctrl_c_event_matching(self) -> None:
        kp = pml.X_KEY_PRESS
        kr = pml.X_KEY_RELEASE
        ctrl = pml.X_CONTROL_MASK
        # Allowed: Ctrl+c / Ctrl+C, including CapsLock and NumLock toggled on, and layout fallback
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl, pml.XK_C_LOWER))
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl, pml.XK_C_UPPER))
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl | pml.X_LOCK_MASK, pml.XK_C_LOWER))
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl | pml.X_MOD2_MASK, pml.XK_C_LOWER))
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl | pml.X_LOCK_MASK | pml.X_MOD2_MASK, pml.XK_C_UPPER))
        self.assertTrue(pml.is_ctrl_c_event(kp, ctrl, 0x06C3, fallback_keysym=pml.XK_C_LOWER))

        # Blocked: releases, wrong keys, extra modifiers, plain keys, mouse events
        self.assertFalse(pml.is_ctrl_c_event(kr, ctrl, pml.XK_C_LOWER))
        self.assertFalse(pml.is_ctrl_c_event(pml.X_BUTTON_PRESS, ctrl, pml.XK_C_LOWER))
        self.assertFalse(pml.is_ctrl_c_event(kp, 0, pml.XK_C_LOWER))
        self.assertFalse(pml.is_ctrl_c_event(kp, ctrl | pml.X_SHIFT_MASK, pml.XK_C_UPPER))
        self.assertFalse(pml.is_ctrl_c_event(kp, ctrl | pml.X_MOD1_MASK, pml.XK_C_LOWER))
        self.assertFalse(pml.is_ctrl_c_event(kp, ctrl | pml.X_MOD4_MASK, pml.XK_C_LOWER))
        self.assertFalse(pml.is_ctrl_c_event(kp, ctrl, 0x0064))  # Ctrl+d
        self.assertFalse(pml.is_ctrl_c_event(kp, 0, 0xFF1B))     # Escape

    def test_x11_ctypes_abi_layout(self) -> None:
        if ctypes.sizeof(ctypes.c_void_p) == 8:
            self.assertEqual(ctypes.sizeof(pml.XEvent), 192)
            self.assertEqual(ctypes.sizeof(pml.XKeyEvent), 96)
            self.assertEqual(ctypes.sizeof(pml.XColor), 16)
            self.assertEqual(pml.XKeyEvent.type.offset, 0)
            self.assertEqual(pml.XKeyEvent.window.offset, 32)
            self.assertEqual(pml.XKeyEvent.state.offset, 80)
            self.assertEqual(pml.XKeyEvent.keycode.offset, 84)

    def test_idle_inhibitor_dbus_lifecycle(self) -> None:
        calls: list[tuple[str, str, tuple]] = []

        class FakeVariant:
            def __init__(self, _sig: str, val: tuple) -> None:
                self._val = val

            def unpack(self) -> tuple:
                return self._val

        class FakeBus:
            def call_sync(self, bus_name, _obj_path, _iface, method, params, *_rest):
                calls.append((bus_name, method, params.unpack()))
                if method == "Inhibit":
                    return FakeVariant("(u)", (101 if "gnome" in bus_name else 202,))
                return None

        class FakeGio:
            class BusType:
                SESSION = 2

            class DBusCallFlags:
                NONE = 0

            @staticmethod
            def bus_get_sync(_bus_type, _cancellable):
                return FakeBus()

        class FakeGLib:
            Variant = FakeVariant

            class VariantType:
                @staticmethod
                def new(sig: str) -> str:
                    return sig

        with mock.patch.object(pml, "_import_gio", return_value=(FakeGio, FakeGLib)):
            inh = pml.IdleInhibitor("HDMI dual screen")
            active = inh.start(toplevel_xid=0x1234)
            self.assertEqual(active, ["gnome-session", "freedesktop-screensaver"])
            inh.stop()

        self.assertEqual(
            calls,
            [
                ("org.gnome.SessionManager", "Inhibit", ("pimp_my_lock", 0x1234, "HDMI dual screen", 12)),
                ("org.freedesktop.ScreenSaver", "Inhibit", ("pimp_my_lock", "HDMI dual screen")),
                ("org.gnome.SessionManager", "Uninhibit", (101,)),
                ("org.freedesktop.ScreenSaver", "UnInhibit", (202,)),
            ],
        )

    def test_idle_confirm_prompts(self) -> None:
        import io
        import os

        cfg = pml.AppConfig()
        msg = pml.format_idle_confirm_message(cfg)
        self.assertIn("Ctrl + C", msg)
        self.assertIn("HOW TO CUT / STOP", msg)

        # 1. skip_confirm=True prints banner and returns True without asking
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertTrue(pml.confirm_idle_start(cfg, skip_confirm=True, is_tty=True))
        self.assertIn("Ctrl + C", buf.getvalue())

        # 2. Interactive TTY accepts y / YES, rejects empty / n, re-prompts invalid input
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertTrue(pml.confirm_idle_start(cfg, is_tty=True, input_fn=lambda _p: "y"))
            self.assertTrue(pml.confirm_idle_start(cfg, is_tty=True, input_fn=lambda _p: "YES"))
            self.assertFalse(pml.confirm_idle_start(cfg, is_tty=True, input_fn=lambda _p: ""))
            self.assertFalse(pml.confirm_idle_start(cfg, is_tty=True, input_fn=lambda _p: "n"))

        answers = iter(["maybe", "y"])
        buf = io.StringIO()
        with mock.patch("sys.stdout", buf):
            self.assertTrue(pml.confirm_idle_start(cfg, is_tty=True, input_fn=lambda _p: next(answers)))
        self.assertIn("Please type 'y'", buf.getvalue())

        # 3. KeyboardInterrupt / EOFError cancel cleanly
        def _raise_kb(_p: str) -> str:
            raise KeyboardInterrupt

        def _raise_eof(_p: str) -> str:
            raise EOFError

        with mock.patch("sys.stdout", io.StringIO()):
            self.assertFalse(pml.confirm_idle_start(cfg, is_tty=True, input_fn=_raise_kb))
            self.assertFalse(pml.confirm_idle_start(cfg, is_tty=True, input_fn=_raise_eof))

        # 4. Non-TTY with GTK + DISPLAY delegates to GTK confirm dialog
        gtk_called: list[bool] = []

        def _fake_gtk_confirm(_bundle) -> bool:
            gtk_called.append(True)
            return True

        with mock.patch.dict(os.environ, {"DISPLAY": ":0"}, clear=False):
            self.assertTrue(
                pml.confirm_idle_start(
                    cfg,
                    is_tty=False,
                    gtk_importer=lambda: ("fake_gtk",),
                    gtk_confirm_fn=_fake_gtk_confirm,
                )
            )
        self.assertEqual(gtk_called, [True])

        # 4b. Verify confirm_idle_start_gtk builds dialog cleanly with OK and Cancel
        class FakeStyleCtx:
            def __init__(self) -> None:
                self.classes: list[str] = []

            def add_class(self, cls: str) -> None:
                self.classes.append(cls)

        class FakeBtn:
            def __init__(self, label: str) -> None:
                self.label = label
                self.ctx = FakeStyleCtx()

            def get_style_context(self) -> FakeStyleCtx:
                return self.ctx

        created_dlgs: list[object] = []

        class FakeDialog:
            def __init__(self, **kwargs) -> None:
                self.kwargs = kwargs
                self.title = ""
                self.secondary = ""
                self.buttons: list[tuple[str, int]] = []
                self.destroyed = False
                self.keep_above = False
                created_dlgs.append(self)

            def set_title(self, t: str) -> None:
                self.title = t

            def set_position(self, _pos) -> None:
                pass

            def set_keep_above(self, val: bool) -> None:
                self.keep_above = val

            def format_secondary_text(self, txt: str) -> None:
                self.secondary = txt

            def add_button(self, label: str, resp: int) -> FakeBtn:
                self.buttons.append((label, resp))
                return FakeBtn(label)

            def set_default_response(self, _resp: int) -> None:
                pass

            def run(self) -> int:
                return next_resp[0]

            def destroy(self) -> None:
                self.destroyed = True

        next_resp = [1]

        class FakeGtk:
            MessageDialog = FakeDialog

            class MessageType:
                INFO = 0

            class ButtonsType:
                NONE = 0

            class WindowPosition:
                CENTER = 1

            class ResponseType:
                OK = 1
                CANCEL = 2

            @staticmethod
            def events_pending() -> bool:
                return False

            @staticmethod
            def main_iteration_do(_blocking: bool) -> None:
                pass

        self.assertTrue(pml.confirm_idle_start_gtk((FakeGtk,)))
        self.assertTrue(created_dlgs[-1].destroyed)
        self.assertTrue(created_dlgs[-1].keep_above)
        self.assertIn("Ctrl + C", created_dlgs[-1].secondary)
        next_resp[0] = 2
        self.assertFalse(pml.confirm_idle_start_gtk((FakeGtk,), parent="win"))
        self.assertFalse(created_dlgs[-1].keep_above)

        # 5. Non-TTY without GTK fails closed
        err_buf = io.StringIO()
        with mock.patch("sys.stderr", err_buf):
            self.assertFalse(
                pml.confirm_idle_start(cfg, is_tty=False, gtk_importer=lambda: None)
            )
        self.assertIn("--yes", err_buf.getvalue())

    def test_run_idle_screen_lifecycle_and_grab_cleanup(self) -> None:
        class FakeX11:
            def __init__(self, grab_result=(True, True), ctrl_c_after=2) -> None:
                self.grab_result = grab_result
                self.ctrl_c_after = ctrl_c_after
                self.polls = 0
                self.actions: list[str] = []

            def get_screen_size(self):
                return (1920, 1080)

            def create_idle_shield_window(self, bg_hex: str):
                self.actions.append(f"create_shield:{bg_hex}")
                return (777, 888)

            def grab_all_inputs(self, wid: int, cursor: int, timeout: float = 3.0):
                self.actions.append(f"grab:{wid}:{cursor}")
                return self.grab_result

            def ungrab_all_inputs(self):
                self.actions.append("ungrab")

            def connection_number(self):
                return -1

            def drain_idle_events(self):
                self.polls += 1
                return self.polls >= self.ctrl_c_after

            def reset_screensaver(self):
                self.actions.append("reset_screensaver")

            def restack_top_to_bottom(self, wids):
                self.actions.append(f"restack:{list(wids)}")

            def destroy_window(self, wid: int):
                self.actions.append(f"destroy:{wid}")

            def free_cursor(self, cursor: int):
                self.actions.append(f"free_cursor:{cursor}")

            def close(self):
                self.actions.append("close")

        class FakeInhibitor:
            def __init__(self, _reason: str) -> None:
                self.started = False
                self.stopped = False

            def start(self, toplevel_xid: int = 0):
                self.started = True
                return ["fake-dbus"]

            def stop(self):
                self.stopped = True

        # 0. Declined confirmation: exits 0 without touching X11 or inhibitor
        declined_x11_called = [False]

        def _should_not_open_x11():
            declined_x11_called[0] = True
            return FakeX11()

        cfg = pml.AppConfig()
        cfg.idle.show_media = False
        rc_declined = pml.run_idle_screen(
            cfg,
            x11_factory=_should_not_open_x11,
            inhibitor_factory=lambda r: FakeInhibitor(r),
            gtk_importer=lambda: None,
            confirm_fn=lambda _c: False,
        )
        self.assertEqual(rc_declined, 0)
        self.assertFalse(declined_x11_called[0])

        # 1. Normal lifecycle: ignores non-Ctrl+C polls, exits on Ctrl+C, cleans everything up
        fake_x11 = FakeX11(grab_result=(True, True), ctrl_c_after=3)
        fake_inh_holder: list[FakeInhibitor] = []

        def _make_inh(reason: str) -> FakeInhibitor:
            inst = FakeInhibitor(reason)
            fake_inh_holder.append(inst)
            return inst

        rc = pml.run_idle_screen(
            cfg,
            x11_factory=lambda: fake_x11,
            inhibitor_factory=_make_inh,
            gtk_importer=lambda: None,
            confirm_fn=lambda _c: True,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(fake_x11.polls, 3)
        self.assertTrue(fake_inh_holder[0].started)
        self.assertTrue(fake_inh_holder[0].stopped)
        self.assertIn("create_shield:#0B0D12", fake_x11.actions)
        self.assertIn("grab:777:888", fake_x11.actions)
        self.assertIn("reset_screensaver", fake_x11.actions)
        self.assertIn("ungrab", fake_x11.actions)
        self.assertIn("destroy:777", fake_x11.actions)
        self.assertIn("free_cursor:888", fake_x11.actions)
        self.assertIn("close", fake_x11.actions)

        # 2. Failed pointer grab: cleanly ungrabs partial grab, destroys shield, returns 1
        fail_x11 = FakeX11(grab_result=(True, False))
        fail_inh_holder: list[FakeInhibitor] = []

        def _make_fail_inh(reason: str) -> FakeInhibitor:
            inst = FakeInhibitor(reason)
            fail_inh_holder.append(inst)
            return inst

        rc_fail = pml.run_idle_screen(
            cfg,
            x11_factory=lambda: fail_x11,
            inhibitor_factory=_make_fail_inh,
            gtk_importer=lambda: None,
            confirm_fn=lambda _c: True,
        )
        self.assertEqual(rc_fail, 1)
        self.assertFalse(fail_inh_holder[0].started)
        self.assertIn("ungrab", fail_x11.actions)
        self.assertIn("destroy:777", fail_x11.actions)
        self.assertIn("free_cursor:888", fail_x11.actions)
        self.assertIn("close", fail_x11.actions)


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

    def test_offscreen_idle_hud_render_standalone_and_media(self) -> None:
        bundle = pml._import_gtk3()
        if bundle is None:
            self.skipTest("GTK3/Cairo not installed in test environment")
        _Gtk, _Gdk, _GdkPixbuf, _GLib, Pango, PangoCairo, cairo, _ = bundle

        cfg = pml.AppConfig()
        cfg.idle.message = "Laptop on HDMI"
        now = datetime.datetime(2026, 12, 7, 14, 35, 0)

        standalone = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1280, 720)
        cr1 = cairo.Context(standalone)
        pml.draw_idle_hud_on_cairo(
            cr1, 1280, 720, cfg, 754.0, False, cairo, Pango, PangoCairo, now=now,
        )
        self.assertTrue(any(b != 0 for b in bytes(standalone.get_data())))

        media_overlay = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1280, 720)
        cr2 = cairo.Context(media_overlay)
        pml.draw_idle_hud_on_cairo(
            cr2, 1280, 720, cfg, 754.0, True, cairo, Pango, PangoCairo, now=now,
        )
        # Center pixel AND entire bottom bar strip must remain completely transparent
        stride = media_overlay.get_stride()
        buf = bytes(media_overlay.get_data())
        center_offset = (720 // 2) * stride + (1280 // 2) * 4
        self.assertEqual(buf[center_offset:center_offset + 4], b"\x00\x00\x00\x00")
        bottom_strip = buf[(720 - 120) * stride:]
        self.assertFalse(any(b != 0 for b in bottom_strip))
        # Top-right clock must still be rendered
        self.assertTrue(any(b != 0 for b in buf))

        # When idle.show_clock is False, media overlay HUD must be 100% transparent
        cfg_no_clock = pml.AppConfig()
        cfg_no_clock.clock.enabled = True
        cfg_no_clock.idle.show_clock = False
        empty_overlay = cairo.ImageSurface(cairo.FORMAT_ARGB32, 1280, 720)
        pml.draw_idle_hud_on_cairo(
            cairo.Context(empty_overlay), 1280, 720, cfg_no_clock, 754.0, True, cairo, Pango, PangoCairo, now=now,
        )
        self.assertFalse(any(b != 0 for b in bytes(empty_overlay.get_data())))


if __name__ == "__main__":
    unittest.main()
