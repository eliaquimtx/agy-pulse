from pathlib import Path
from scripts import build_ui


def test_build_ui_generates_self_contained_outputs_and_check_passes(tmp_path: Path):
    src = tmp_path / "ui" / "src"
    src.mkdir(parents=True)
    (src / "tokens.css").write_text(".pulse-ui { --brand: #1D5BD6; }\n", encoding="utf-8")
    (src / "dashboard.template.html").write_text(
        "<!doctype html><html><head><style>/*__PULSE_TOKENS_CSS__*/</style></head>"
        "<body><div id='pulse-app-root'></div><script>/*__PULSE_APP_JS__*/</script></body></html>",
        encoding="utf-8",
    )
    for name in build_ui.BUNDLE_ORDER:
        (src / name).write_text(f"// {name}\n", encoding="utf-8")

    res = build_ui.build_ui(root=tmp_path, check=False)
    assert res["ok"] is True
    assert (tmp_path / "ui" / "dashboard.html").stat().st_size < 1024 * 1024
    assert ".pulse-ui" in (tmp_path / "ui" / "dashboard.html").read_text(encoding="utf-8")
    assert build_ui.build_ui(root=tmp_path, check=True)["in_sync"] is True
