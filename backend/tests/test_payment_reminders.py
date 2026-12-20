"""Напоминания об оплате: какой этап уже должен уйти."""

from datetime import timedelta

from app.services.payment_reminders import due_reminder_stage

OFFSETS = [5, 45, 180, 1440]


def test_no_reminder_before_first_offset():
    assert due_reminder_stage(timedelta(minutes=4), OFFSETS, 0) == 0


def test_first_reminder_at_five_minutes():
    assert due_reminder_stage(timedelta(minutes=5), OFFSETS, 0) == 1


def test_skips_missed_reminders_and_keeps_latest():
    # Сервер молчал час: клиенту уходит третье напоминание, а не все сразу.
    assert due_reminder_stage(timedelta(minutes=180), OFFSETS, 0) == 3


def test_already_sent_stage_is_not_repeated():
    assert due_reminder_stage(timedelta(minutes=50), OFFSETS, 2) == 2
