"""Черновик заказа не попадает в CRM до «Подтвердить» (реальная PostgreSQL).

Баг заказчика: клиент выбрал чехол, не подтвердил и нажал «Назад» — в боте «Заказ отменён»,
а в CRM висел левый заказ. Заказ создавался сразу «Согласован чехол».
"""

from types import SimpleNamespace

import pytest

from tests import test_payment_stock_gate_db as gate

# Те же фикстуры, что у проверки склада: заказ создаётся через настоящий POST /orders.
world, api = gate.world, gate.api
A, DB_URL, _order_body, _stock = gate.A, gate.DB_URL, gate._order_body, gate._stock

pytestmark = pytest.mark.skipif(not DB_URL, reason="нужна PostgreSQL: TEST_DATABASE_URL")

ADMIN = SimpleNamespace(role="admin")


async def _crm_ids(world) -> list[int]:
    from app.api.v1.admin.orders import list_orders

    rows = await list_orders(ADMIN, world.session)
    return [r.id for r in rows]


async def _create(api, world) -> int:
    await _stock(world.session, A, 1, 1)
    res = await api.post("/api/v1/orders", json=_order_body(world, A))
    assert res.status_code == 200, res.text
    return res.json()["id"]


async def test_new_order_is_a_draft_hidden_from_crm(api, world) -> None:
    oid = await _create(api, world)
    assert (await api.get(f"/api/v1/orders/{oid}")).json()["status"] == "model_selected"
    assert oid not in await _crm_ids(world)


async def test_dashboard_does_not_count_drafts(api, world) -> None:
    from app.api.v1.admin.stats import dashboard_stats

    before = (await dashboard_stats(ADMIN, world.session)).orders_total
    await _create(api, world)
    assert (await dashboard_stats(ADMIN, world.session)).orders_total == before


async def test_confirm_puts_order_into_crm(api, world) -> None:
    oid = await _create(api, world)
    res = await api.post(f"/api/v1/orders/{oid}/confirm")
    assert res.status_code == 200
    assert res.json()["status"] == "case_confirmed"
    assert oid in await _crm_ids(world)


async def test_confirm_is_idempotent_and_never_moves_back(api, world) -> None:
    oid = await _create(api, world)
    await api.post(f"/api/v1/orders/{oid}/confirm")
    again = await api.post(f"/api/v1/orders/{oid}/confirm")
    assert again.json()["status"] == "case_confirmed"
    paid = await world.make_order(status="prepayment_paid")
    res = await api.post(f"/api/v1/orders/{paid.id}/confirm")
    assert res.json()["status"] == "prepayment_paid"


async def test_back_cancels_draft_and_it_never_reaches_crm(api, world) -> None:
    oid = await _create(api, world)
    res = await api.post(f"/api/v1/orders/{oid}/cancel-draft")
    assert res.json() == {"cancelled": True}
    assert (await api.get(f"/api/v1/orders/{oid}")).json()["status"] == "draft_cancelled"
    assert oid not in await _crm_ids(world)
    late = await api.post(f"/api/v1/orders/{oid}/confirm")
    assert late.status_code == 409, "отменённый черновик подтвердить нельзя"


async def test_back_cannot_cancel_confirmed_order(api, world) -> None:
    oid = await _create(api, world)
    await api.post(f"/api/v1/orders/{oid}/confirm")
    res = await api.post(f"/api/v1/orders/{oid}/cancel-draft")
    assert res.json() == {"cancelled": False}
    assert (await api.get(f"/api/v1/orders/{oid}")).json()["status"] == "case_confirmed"


async def test_payment_link_confirms_draft_for_old_bots(api, world, monkeypatch) -> None:
    """Старый бот не зовёт /confirm: оплаченный заказ не должен остаться невидимым в CRM."""
    from app.api.v1 import payments

    async def fake_link(session, payment, order, description):
        return "https://pay.test"

    monkeypatch.setattr(payments, "_robokassa_link", fake_link)
    oid = await _create(api, world)
    res = await api.post("/api/v1/payments/link", json={"order_id": oid, "kind": "prepayment"})
    assert res.status_code == 200, res.text
    assert (await api.get(f"/api/v1/orders/{oid}")).json()["status"] == "case_confirmed"
    assert oid in await _crm_ids(world)


async def test_unknown_order_is_404(api) -> None:
    assert (await api.post("/api/v1/orders/999999999/confirm")).status_code == 404
    assert (await api.post("/api/v1/orders/999999999/cancel-draft")).status_code == 404
