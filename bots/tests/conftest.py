"""Тесты бота не ходят в живой backend за текстами на каждом апдейте."""

from __future__ import annotations

import os

import pytest

os.environ.setdefault("TG_BOT_TOKEN", "123456:test")

from bots.core.texts import texts  # noqa: E402


@pytest.fixture(autouse=True)
def _skip_live_text_refresh(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _noop(ttl: float = 3.0) -> None:
        return None

    monkeypatch.setattr(texts, "ensure_fresh", _noop)
