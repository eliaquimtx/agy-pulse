import re
from pathlib import Path
from scripts import build_ui


def test_zero_emojis_and_zero_external_urls_and_bundle_size_under_1mib():
    emoji_re = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")
    for p in list(Path("ui/src").glob("*")) + [Path("hooks/collect.py")]:
        assert not emoji_re.search(p.read_text(encoding="utf-8")), f"Emoji found in {p}"
    res = build_ui.build_ui(check=True)
    assert res["in_sync"] is True
    assert res["dashboard_bytes"] < 1024 * 1024
    html = Path("ui/dashboard.html").read_text(encoding="utf-8")
    assert not re.search(r"https?://", html)
    assert "thumbs-up" in Path("ui/src/icons.js").read_text(encoding="utf-8")


def test_diagnostico_tab_and_transport_methods_present():
    app_js = Path("ui/src/app.js").read_text(encoding="utf-8")
    assert "id: 'diagnostico'" in app_js
    assert "viewsDiagnostico" in app_js
    diag_js = Path("ui/src/views_diagnostico.js").read_text(encoding="utf-8")
    for sub in ("contexto", "saude", "produtividade"):
        assert sub in diag_js
    transport_js = Path("ui/src/transport.js").read_text(encoding="utf-8")
    for fn in ("getDiagnostics", "getAccountSchedule", "snoozeChat"):
        assert fn in transport_js
