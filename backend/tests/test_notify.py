"""Авторизация эндпоинта уведомлений для внешнего бота."""

import pytest
from fastapi import HTTPException

from app.api.v1 import notify as api


async def test_disabled_without_token(monkeypatch) -> None:
    monkeypatch.setattr(api.settings, "notify_api_token", None)
    with pytest.raises(HTTPException) as e:
        await api.require_notify_token("Bearer anything")
    assert e.value.status_code == 503


@pytest.mark.parametrize("header", [None, "", "Bearer wrong", "secret", "Basic secret"])
async def test_rejects_bad_token(monkeypatch, header) -> None:
    monkeypatch.setattr(api.settings, "notify_api_token", "secret")
    with pytest.raises(HTTPException) as e:
        await api.require_notify_token(header)
    assert e.value.status_code == 401


async def test_accepts_bearer(monkeypatch) -> None:
    monkeypatch.setattr(api.settings, "notify_api_token", "secret")
    await api.require_notify_token("Bearer secret")
    await api.require_notify_token("bearer secret")
