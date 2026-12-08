import re
import subprocess
from pathlib import Path
from scripts import build_ui

ROOT = Path(__file__).resolve().parents[1]
INLINE_SCRIPT_RE = re.compile(r"<script(?:\s[^>]*)?>(.*?)</script>", re.DOTALL | re.IGNORECASE)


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


def test_real_repo_ui_is_in_sync_and_inline_scripts_pass_node_check(tmp_path: Path):
    res = build_ui.build_ui(root=ROOT, check=True)
    assert res["in_sync"] is True, f"ui/src is out of sync with compiled ui/: {res}"

    for name in ("dashboard.html", "aux_pane.html", "hud.html"):
        html = (ROOT / "ui" / name).read_text(encoding="utf-8")
        for idx, match in enumerate(INLINE_SCRIPT_RE.finditer(html)):
            code = match.group(1).strip()
            if not code:
                continue
            tmp_js = tmp_path / f"{name}.{idx}.js"
            tmp_js.write_text(code, encoding="utf-8")
            proc = subprocess.run(
                ["node", "--check", str(tmp_js)],
                capture_output=True,
                text=True,
                check=False,
            )
            assert proc.returncode == 0, f"{name} inline script #{idx} failed node --check: {proc.stderr}"
