import unittest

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
        cmd = hud_popup.build_edge_fallback_cmd("http://127.0.0.1:45123/hud", 360, 54)
        self.assertTrue(any("--app=http://127.0.0.1:45123/hud" in a for a in cmd))


if __name__ == "__main__":
    unittest.main()
