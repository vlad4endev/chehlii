"""Клиент единого backend (FastAPI). Боты не держат свою БД — всё через API."""

from __future__ import annotations

import httpx

from bots.core.config import settings


class OutOfStock(Exception):
    """Товара нет на складе: оплатить или заказать нельзя. message — текст для клиента."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def raise_if_out_of_stock(response: httpx.Response) -> None:
    """409 с кодом out_of_stock → OutOfStock с готовым текстом для клиента."""
    if response.status_code != 409:
        return
    try:
        detail = response.json().get("detail")
    except ValueError:
        return
    if isinstance(detail, dict) and detail.get("code") == "out_of_stock":
        raise OutOfStock(str(detail.get("message") or "Этого товара сейчас нет в наличии."))


class OrderCancelled(Exception):
    """Заказ уже отменён — подтвердить нельзя. message — текст для клиента."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


def _detail(response: httpx.Response) -> str:
    try:
        detail = response.json().get("detail")
    except ValueError:
        return ""
    return detail.strip() if isinstance(detail, str) else ""


class Backend:
    def __init__(self) -> None:
        headers = (
            {"X-Internal-Token": settings.internal_api_token}
            if settings.internal_api_token
            else None
        )
        self._client = httpx.AsyncClient(
            base_url=settings.backend_url, timeout=15.0, headers=headers
        )

    async def close(self) -> None:
        await self._client.aclose()

    async def upsert_client(
        self, channel: str, channel_user_id: str, nickname: str | None = None,
        phone: str | None = None,
    ) -> dict:
        r = await self._client.post(
            "/clients/upsert",
            json={
                "channel": channel,
                "channel_user_id": channel_user_id,
                "nickname": nickname,
                "phone": phone,
            },
        )
        r.raise_for_status()
        return r.json()

    async def mark_journey(self, client_id: int, code: str) -> None:
        """Best-effort: не роняем бота если не удалось записать шаг."""
        try:
            await self._client.post(f"/clients/{client_id}/journey", json={"code": code})
        except httpx.HTTPError:
            pass

    async def get_messages(self) -> list[dict]:
        r = await self._client.get("/bot-messages")
        r.raise_for_status()
        return r.json()

    async def cache_bot_file_id(self, code: str, file_id: str) -> None:
        """Best-effort: сохранить Telegram file_id кружка после первой отправки."""
        try:
            await self._client.patch(
                f"/bot-messages/{code}/file-id",
                json={"media_file_id_tg": file_id},
            )
        except httpx.HTTPError:
            pass

    async def activate_promo(self, client_id: int, code: str) -> dict:
        r = await self._client.post(
            "/promo/activate", json={"client_id": client_id, "code": code}
        )
        if r.status_code >= 400:
            detail = ""
            try:
                detail = (r.json() or {}).get("detail") or ""
            except Exception:  # noqa: BLE001
                detail = r.text
            raise ValueError(detail or "Не удалось активировать промокод")
        return r.json()

    async def get_order(self, order_id: int) -> dict:
        r = await self._client.get(f"/orders/{order_id}")
        r.raise_for_status()
        return r.json()

    async def create_order(
        self, client_id: int, case_type_id: int, branch: str, model_name: str
    ) -> dict:
        r = await self._client.post(
            "/orders",
            json={
                "client_id": client_id,
                "case_type_id": case_type_id,
                "branch": branch,
                "model_name": model_name,
            },
        )
        raise_if_out_of_stock(r)
        r.raise_for_status()
        return r.json()

    async def update_order(self, order_id: int, **fields) -> dict:
        r = await self._client.patch(f"/orders/{order_id}", json=fields)
        r.raise_for_status()
        return r.json()

    async def payment_link(self, order_id: int, kind: str = "prepayment") -> dict:
        r = await self._client.post("/payments/link", json={"order_id": order_id, "kind": kind})
        raise_if_out_of_stock(r)
        r.raise_for_status()
        return r.json()

    async def sync_payment(self, payment_id: int) -> dict:
        """Сверить счёт с Robokassa и продолжить сценарий, если оплата уже прошла."""
        r = await self._client.post(f"/payments/{payment_id}/sync")
        r.raise_for_status()
        return r.json()

    async def client_orders(self, client_id: int, scope: str = "delivery") -> list[dict]:
        """scope=delivery — для раздела «Доставки»; active — все незавершённые заказы."""
        r = await self._client.get(f"/clients/{client_id}/orders", params={"scope": scope})
        r.raise_for_status()
        return r.json()

    async def confirm_order(self, order_id: int) -> dict:
        """Клиент нажал «Подтвердить»: черновик → заказ в CRM. OrderCancelled — уже отменён."""
        r = await self._client.post(f"/orders/{order_id}/confirm")
        if r.status_code == 409:
            raise OrderCancelled(_detail(r) or "Заказ отменён — выберите чехол заново.")
        r.raise_for_status()
        return r.json()

    async def cancel_draft(self, order_id: int) -> bool:
        """«Отменить» до подтверждения. False — заказ уже подтверждён, отменяет менеджер."""
        r = await self._client.post(f"/orders/{order_id}/cancel-draft")
        r.raise_for_status()
        return bool(r.json().get("cancelled"))

    async def resend_mockup(self, order_id: int) -> bool:
        """Поставить макет в outbox ещё раз. False — макета нет или он уже не ждёт ответа."""
        r = await self._client.post(f"/orders/{order_id}/resend-mockup")
        r.raise_for_status()
        return bool(r.json().get("queued"))

    async def delivery_options(self) -> dict:
        r = await self._client.get("/delivery/options")
        r.raise_for_status()
        return r.json()

    async def cdek_pickup_points(self, location: str, limit: int = 8) -> list[dict]:
        r = await self._client.get(
            "/delivery/cdek/pickup-points",
            params={"location": location, "limit": limit},
            timeout=40.0,
        )
        r.raise_for_status()
        return r.json()

    async def yandex_pickup_points(
        self,
        location: str | None,
        limit: int = 8,
        *,
        latitude: float | None = None,
        longitude: float | None = None,
    ) -> list[dict]:
        params: dict = {"limit": limit}
        if location:
            params["location"] = location
        if latitude is not None and longitude is not None:
            params.update(lat=latitude, lon=longitude)
        r = await self._client.get(
            "/delivery/yandex/pickup-points",
            params=params,
            timeout=40.0,
        )
        r.raise_for_status()
        return r.json()

    async def ozon_pickup_points(self, location: str, limit: int = 8) -> list[dict]:
        r = await self._client.get(
            "/delivery/ozon/pickup-points",
            params={"location": location, "limit": limit},
            timeout=40.0,
        )
        r.raise_for_status()
        return r.json()

    async def ozon_check_client(self, phone: str) -> dict:
        r = await self._client.post(
            "/delivery/ozon/check-client", json={"phone": phone}, timeout=20.0
        )
        r.raise_for_status()
        return r.json()

    async def cdek_quote(self, order_id: int, **fields) -> dict:
        r = await self._client.post(
            f"/delivery/cdek/orders/{order_id}/quote", json=fields, timeout=40.0
        )
        r.raise_for_status()
        return r.json()

    async def yandex_select(self, order_id: int, **fields) -> dict:
        r = await self._client.post(
            f"/delivery/yandex/orders/{order_id}/select", json=fields, timeout=40.0
        )
        r.raise_for_status()
        return r.json()

    async def ozon_quote(self, order_id: int, **fields) -> dict:
        r = await self._client.post(
            f"/delivery/ozon/orders/{order_id}/quote", json=fields, timeout=40.0
        )
        r.raise_for_status()
        return r.json()

    async def delivery_fulfill(self, order_id: int) -> dict:
        r = await self._client.post(f"/delivery/orders/{order_id}/fulfill", timeout=40.0)
        r.raise_for_status()
        return r.json()

    async def cdek_fulfill(self, order_id: int) -> dict:
        return await self.delivery_fulfill(order_id)

    async def add_client_file(self, order_id: int, filename: str, content: bytes) -> dict:
        r = await self._client.post(
            f"/orders/{order_id}/client-file", files={"file": (filename, content)}
        )
        r.raise_for_status()
        return r.json()

    async def mockup_response(self, order_id: int, approved: bool) -> dict:
        r = await self._client.post(
            f"/orders/{order_id}/mockup-response", json={"approved": approved}
        )
        r.raise_for_status()
        return r.json()

    # ── Исходящая очередь (backend → клиент через бота) ──
    async def get_outbox(self, channel: str, limit: int = 10) -> list[dict]:
        r = await self._client.get("/outbox", params={"channel": channel, "limit": limit})
        r.raise_for_status()
        return r.json()

    async def mark_outbox_sent(self, msg_id: int) -> None:
        r = await self._client.post(f"/outbox/{msg_id}/sent")
        r.raise_for_status()

    async def consult_upload(self, filename: str, content: bytes) -> dict:
        r = await self._client.post(
            "/consult/files", files={"file": (filename, content)}, timeout=40.0
        )
        r.raise_for_status()
        return r.json()

    async def consult_send(
        self, client_id: int, text: str | None = None, media: list | None = None
    ) -> dict:
        r = await self._client.post(
            "/consult/messages",
            json={"client_id": client_id, "text": text, "media": media or []},
        )
        r.raise_for_status()
        return r.json()

    async def review_is_pending(self, client_id: int) -> bool:
        try:
            r = await self._client.get(f"/reviews/pending/{client_id}")
            r.raise_for_status()
            return bool(r.json().get("pending"))
        except httpx.HTTPError:
            return False

    async def review_upload(self, filename: str, content: bytes) -> dict:
        r = await self._client.post(
            "/reviews/files", files={"file": (filename, content)}, timeout=40.0
        )
        r.raise_for_status()
        return r.json()

    async def review_submit(
        self,
        client_id: int,
        *,
        text: str | None = None,
        photo_url: str | None = None,
        order_id: int | None = None,
    ) -> dict:
        payload: dict = {"client_id": client_id, "text": text, "photo_url": photo_url}
        if order_id is not None:
            payload["order_id"] = order_id
        r = await self._client.post("/reviews", json=payload)
        r.raise_for_status()
        return r.json()

    async def consult_is_open(self, client_id: int) -> bool:
        try:
            r = await self._client.get(f"/consult/open/{client_id}")
            r.raise_for_status()
            return bool(r.json().get("open"))
        except httpx.HTTPError:
            return False

    async def consult_take_pending(
        self,
        *,
        client_id: int | None = None,
        channel: str | None = None,
        channel_user_id: str | None = None,
    ) -> dict | None:
        payload: dict = {}
        if client_id is not None:
            payload["client_id"] = client_id
        if channel and channel_user_id:
            payload["channel"] = channel
            payload["channel_user_id"] = channel_user_id
        try:
            r = await self._client.post("/consult/pending/take", json=payload)
            r.raise_for_status()
            return r.json().get("pending")
        except httpx.HTTPError:
            return None

    async def get_tg_proxy(self) -> dict:
        """Конфиг прокси из админки. Пустой dict — backend недоступен, остаётся env."""
        try:
            r = await self._client.get("/tg-proxy", timeout=10.0)
            r.raise_for_status()
            data = r.json()
            return data if isinstance(data, dict) else {}
        except httpx.HTTPError:
            return {}

    async def report_tg_proxy(
        self,
        *,
        ok: bool,
        detail: str,
        via: str | None = None,
        fingerprint: str | None = None,
    ) -> None:
        try:
            await self._client.post(
                "/tg-proxy/status",
                json={
                    "ok": ok,
                    "detail": detail[:400],
                    "via": via,
                    "fingerprint": fingerprint,
                },
                timeout=10.0,
            )
        except httpx.HTTPError:
            pass


backend = Backend()
