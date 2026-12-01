"""Кэш SPA: index.html перепроверяется, хэшированные бандлы кэшируются надолго.

Баг клиентов: без Cache-Control WebView Telegram держал старый index.html, и вернувшиеся
клиенты работали на устаревшей сборке мини-аппа, пока новые получали свежую.
"""

import importlib

from fastapi.testclient import TestClient


def test_index_revalidates_and_assets_are_immutable(tmp_path, monkeypatch) -> None:
    webroot = tmp_path / "webroot"
    (webroot / "assets").mkdir(parents=True)
    (webroot / "index.html").write_text("miniapp")
    (webroot / "assets" / "index-abc123.js").write_text("console.log(1)")

    import app.main as main

    monkeypatch.setattr(main.settings, "webroot", str(webroot))
    monkeypatch.setattr(main.settings, "webroot_admin", None)
    importlib.reload(main)
    try:
        client = TestClient(main.app)
        assert client.get("/").headers["cache-control"] == "no-cache"
        # SPA-fallback на неизвестный путь тоже отдаёт index.html без долгого кэша.
        assert client.get("/some/route").headers["cache-control"] == "no-cache"
        asset = client.get("/assets/index-abc123.js")
        assert asset.status_code == 200
        assert "immutable" in asset.headers["cache-control"]
    finally:
        importlib.reload(main)
