"""Возврат к заказу по статусу: какой шаг показать клиенту после /start или удаления чата."""

import pytest

from bots.core import resume
from bots.core.resume import Step


def _o(status: str, **kw) -> dict:
    return {"id": 7, "status": status, "case_name": "Кастом", "model_name": "iPhone 15", **kw}


@pytest.mark.parametrize("status", ["case_type_selected", "model_selected", "case_confirmed"])
def test_draft_goes_back_to_confirmation(status: str) -> None:
    assert resume.plan(_o(status)).step == Step.CONFIRM


@pytest.mark.parametrize("status", ["materials_submitted", "prepayment_issued"])
def test_unpaid_order_gets_prepayment_link(status: str) -> None:
    p = resume.plan(_o(status))
    assert (p.step, p.pay_kind) == (Step.PAY, "prepayment")
    assert p.text.startswith("Заказ #7:")


@pytest.mark.parametrize("status", ["mockup_approval", "postpayment_issued"])
def test_approved_mockup_gets_postpayment_link(status: str) -> None:
    p = resume.plan(_o(status))
    assert (p.step, p.pay_kind) == (Step.PAY, "postpayment")


def test_mockup_waiting_answer_is_resent() -> None:
    assert resume.plan(_o("mockup_sent", has_mockup=True)).step == Step.MOCKUP


def test_mockup_status_without_file_does_not_promise_resend() -> None:
    p = resume.plan(_o("mockup_sent", has_mockup=False))
    assert p.step == Step.WAIT
    assert "менеджер" in p.text


@pytest.mark.parametrize(
    "status",
    [
        "postpayment_paid",
        "delivery_service_selection",
        "delivery_address_selection",
        "delivery_payment",
    ],
)
def test_paid_order_opens_delivery(status: str) -> None:
    assert resume.plan(_o(status)).step == Step.DELIVERY


def test_shipped_shows_tracking() -> None:
    p = resume.plan(_o("shipped", tracking_code="CDEK123"))
    assert p.step == Step.SHIPPED
    assert "CDEK123" in p.text


@pytest.mark.parametrize(
    "status", ["prepayment_paid", "handed_to_design", "design_in_progress", "mockup_revision"]
)
def test_in_progress_needs_no_action(status: str) -> None:
    assert resume.plan(_o(status)).step == Step.WAIT


def test_unknown_status_never_crashes() -> None:
    p = resume.plan(_o("something_new"))
    assert p.step == Step.WAIT
    assert "Заказ #7" in p.text


def test_callback_payload_roundtrip() -> None:
    assert resume.order_id_of(f"{resume.CB_PREFIX}42") == 42
    assert resume.order_id_of("resume:abc") is None
    assert resume.order_id_of("order:pick:42") is None
    assert resume.order_id_of(None) is None


def test_find_ignores_orders_of_other_clients() -> None:
    mine = [_o("prepayment_issued")]
    assert resume.find(mine, 7) is mine[0]
    assert resume.find(mine, 8) is None


def test_texts() -> None:
    one = resume.start_text([_o("prepayment_issued")])
    assert "#7 · Кастом · iPhone 15 — ждёт оплату" in one
    assert "3 заказа" in resume.start_text([_o("x")] * 3)
    assert "5 заказов" in resume.start_text([_o("x")] * 5)
    assert "нет заказов в работе" in resume.list_text([])
    assert resume.button_label(_o("x")) == "▶️ Продолжить заказ #7"
