import tempfile
import unittest
from pathlib import Path

from core import settings
from sidecars.hud import hud_popup


class TestHudPopupHelpers(unittest.TestCase):
    def test_parse_hotkey_ctrl_alt_p(self) -> None:
        mods, vk = hud_popup.parse_hotkey("Ctrl+Alt+P")
        self.assertEqual(mods, hud_popup.MOD_CONTROL | hud_popup.MOD_ALT)
        self.assertEqual(vk, ord("P"))

    def test_parse_hotkey_rejects_invalid(self) -> None:
        with self.assertRaises(ValueError):
            hud_popup.parse_hotkey("NotAKey+???")

    def test_edge_fallback_cmd_contains_app_url(self) -> None:
        cmd = hud_popup.build_edge_fallback_cmd(
            "http://127.0.0.1:45123/hud",
            960,
            720,
            x=-1200,
            y=100,
            maximized=True,
        )
        self.assertTrue(any("--app=http://127.0.0.1:45123/hud" in a for a in cmd))
        self.assertIn("--window-position=-1200,100", cmd)
        self.assertIn("--start-maximized", cmd)

    def test_sanitize_window_state_preserves_multimonitor_and_clamps_disconnected(self) -> None:
        dual = (-1920, 0, 3840, 1080)
        st = hud_popup.sanitize_window_state(
            {"x": -1200, "y": 120, "width": 1000, "height": 740, "maximized": True},
            (960, 720),
            virtual_bounds=dual,
        )
        self.assertEqual((st["x"], st["y"], st["width"], st["height"], st["maximized"]), (-1200, 120, 1000, 740, True))

        # Secondary monitor disconnected -> clamps safely into primary (0, 0, 1920, 1080)
        clamped = hud_popup.sanitize_window_state(
            {"x": -1500, "y": 120, "width": 960, "height": 720, "maximized": False},
            (960, 720),
            virtual_bounds=(0, 0, 1920, 1080),
        )
        self.assertGreaterEqual(clamped["x"], 0)
        self.assertLess(clamped["x"], 1920)

    def test_popup_bridge_persists_full_window_geometry_and_maximized(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            cfg_path = Path(tmp) / "settings.json"
            bridge = hud_popup.PopupBridge(settings_path=cfg_path)
            bridge.save_position(2100, 80, width=1100, height=760, maximized=True)
            saved = settings.load_settings(cfg_path).get("popupPosition")
            self.assertEqual(saved, {"x": 2100, "y": 80, "width": 1100, "height": 760, "maximized": True})

    def test_resolve_icon_path_finds_valid_ico(self) -> None:
        ico = hud_popup.resolve_icon_path()
        self.assertIsNotNone(ico)
        assert ico is not None
        raw = ico.read_bytes()
        # ICO magic header: reserved=0, type=1 (icon)
        self.assertEqual(raw[:4], b"\x00\x00\x01\x00")
        self.assertGreater(len(raw), 1000)


if __name__ == "__main__":
    unittest.main()
