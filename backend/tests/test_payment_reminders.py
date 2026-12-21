"""Напоминания об оплате: какой этап уже должен уйти и как часто."""

from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from app.services.payment_reminders import arm_payment_timer, due_reminder_stage, reminder_schedule

OFFSETS = [1440, 2880]


def test_old_short_offsets_become_one_reminder_a_day():
    assert reminder_schedule([5, 45, 180, 1440]) == [1440, 2880]


def test_schedule_keeps_at_most_two_daily_reminders():
    assert reminder_schedule([1440, 2880, 4320]) == [1440, 2880]
    assert reminder_schedule([1440, 1500]) == [1440, 2880]


def test_no_reminder_before_first_day():
    assert due_reminder_stage(timedelta(hours=23), OFFSETS, 0) == 0
    assert due_reminder_stage(timedelta(minutes=6), OFFSETS, 0) == 0


def test_first_reminder_after_one_day():
    assert due_reminder_stage(timedelta(hours=24), OFFSETS, 0) == 1


def test_skips_missed_reminders_and_keeps_latest():
    # Сервер молчал двое суток: клиенту уходит второе напоминание, а не оба сразу.
    assert due_reminder_stage(timedelta(hours=48), OFFSETS, 0) == 2


def test_already_sent_stage_is_not_repeated():
    assert due_reminder_stage(timedelta(hours=30), OFFSETS, 1) == 1


def test_repeat_payment_link_does_not_reset_the_timer():
    issued = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    order = SimpleNamespace(payment_link_issued_at=issued, payment_reminder_stage=1)

    arm_payment_timer(order, now=issued + timedelta(minutes=6))

    assert order.payment_link_issued_at == issued
    assert order.payment_reminder_stage == 1


def test_new_payment_stage_restarts_the_timer():
    issued = datetime(2026, 12, 20, 9, 0, tzinfo=UTC)
    later = issued + timedelta(hours=30)
    order = SimpleNamespace(payment_link_issued_at=issued, payment_reminder_stage=1)

    arm_payment_timer(order, now=later, restart=True)

    assert order.payment_link_issued_at == later
    assert order.payment_reminder_stage == 0
