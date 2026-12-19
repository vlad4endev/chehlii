"""Яндекс Доставка (Platform API): геолокация, ПВЗ, варианты доставки, создание заказа.

Создание доставки идёт через офферы: `offers/create` (варианты + цена) →
`offers/confirm` (бронь) → `request_id` заказа. Прямой `request/create` тоже есть,
но он не возвращает стоимость, а клиент оплачивает доставку до её создания
(статус `delivery_payment` перед `shipped`) — поэтому цена нужна заранее.

ПВЗ: `location/detect` (точный geo_id города) → `pickup-points/list`. Без geo_id
API отдаёт все точки России — первые N выглядят случайными. Курьер до двери:
`custom_location` принимает либо координаты, либо адрес в `details` (ключ Геокодера
не обязателен; это отдельный продукт Карт, не токен Доставки).

Единицы API: деньги — копейки, вес — граммы, габариты — сантиметры.
Прод: https://b2b-authproxy.taxi.yandex.net, тест: https://b2b.taxi.tst.yandex.net.
Док: https://yandex.ru/support/delivery-profile/ru/api/other-day/
"""

from __future__ import annotations

import logging
import math
import re
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

log = logging.getLogger(__name__)

PROD = "https://b2b-authproxy.taxi.yandex.net"
TEST = "https://b2b.taxi.tst.yandex.net"
GEOCODER = "https://geocode-maps.yandex.ru/v1"

# Габариты коробки под чехол — те же, что для СДЭК (см. services/cdek.py).
BOX_CM = (20, 15, 5)
# ponytail: окно забора — 8 часов от `pickup_delay_hours`. Для склада интервал должен
# совпадать с отгрузками в ЛК; если расписание другое — вынести окно в настройки.
PICKUP_WINDOW_HOURS = 8
_TS = "%Y-%m-%dT%H:%M:%SZ"
_RU_PHONE = re.compile(r"^\+7\d{10}$")
_RU_MOBILE = re.compile(r"^\+79\d{9}$")


class YandexDeliveryError(RuntimeError):
    pass


def sanitize_token(raw: str | None) -> str:
    """Убрать кавычки, переносы и префикс Bearer — в поле часто вставляют заголовок целиком."""
    token = (raw or "").strip().strip('"').strip("'")
    if token.lower().startswith("bearer "):
        token = token[7:].strip()
    return "".join(token.split())


def _looks_like_delivery_oauth(apikey: str) -> bool:
    """OAuth Доставки (`y0_…`) в поле Геокодера Яндекс отвечает 403 Invalid api key."""
    key = sanitize_token(apikey).lower()
    return key.startswith("y0_") or key.startswith("y1_")


def normalize_phone(raw: str | None, *, mobile: bool = False) -> str:
    """Схема заявки ждёт «+79529999999»; клиент мог ввести «8 (952) 999-99-99».

    Для получателя (`mobile=True`) нужен мобильный +79… — иначе Platform API
    отвечает 400 «Recipient's phone is invalid» (типичный баг MAX vCard).
    """
    digits = "".join(c for c in (raw or "") if c.isdigit())
    if len(digits) == 11 and digits[0] in "78":
        digits = "7" + digits[1:]
    elif len(digits) == 10:
        digits = "7" + digits
    phone = f"+{digits}" if digits else ""
    pattern = _RU_MOBILE if mobile else _RU_PHONE
    if not pattern.fullmatch(phone):
        raise YandexDeliveryError(
            "телефон получателя должен быть мобильным в формате +79XXXXXXXXX"
            if mobile
            else "телефон должен быть в формате +7XXXXXXXXXX"
        )
    return phone


# Коды из справочника ошибок Platform API → что делать оператору.
_ERROR_HINTS = {
    "pickups_not_configured": (
        "у склада не настроен график забора. Через API он не создаётся — его задаёт "
        "персональный менеджер Яндекс Доставки (или ЛК) для этого склада"
    ),
    "no_delivery_options": (
        "нет вариантов доставки на этот интервал забора: проверьте график забора склада "
        "и «Забор со склада через, ч» в настройках"
    ),
}

# Допустимые значения billing_info.payment_method (Platform API).
PAYMENT_ALREADY_PAID = "already_paid"
PAYMENT_ON_RECEIPT = frozenset({"card_on_receipt", "postpay"})
_PAYMENT_METHODS = frozenset({PAYMENT_ALREADY_PAID}) | PAYMENT_ON_RECEIPT


def resolve_payment_method(cfg: dict, *, pickup_point_id: str | None) -> str:
    """Способ оплаты для заявки.

    Клиент платит в боте до `offers/confirm` (вариант A) — для ПВЗ всегда
    `already_paid`: многие пункты выдачи не принимают оплату при получении, и API
    отвечает 400 «Pickup point doesn't accept payment on delivery».
    """
    method = (cfg.get("payment_method") or PAYMENT_ALREADY_PAID).strip()
    if method not in _PAYMENT_METHODS:
        method = PAYMENT_ALREADY_PAID
    if pickup_point_id and method in PAYMENT_ON_RECEIPT:
        return PAYMENT_ALREADY_PAID
    return method


def _api_error(path: str, r: httpx.Response) -> YandexDeliveryError:
    try:
        payload = r.json() or {}
    except ValueError:
        payload = {}
    code = str(payload.get("code") or "")
    message = str(payload.get("message") or "")
    if code in _ERROR_HINTS:
        return YandexDeliveryError(f"{path}: {_ERROR_HINTS[code]} [{code}]")
    # Platform API иногда отдаёт validation_error без отдельного кода полей.
    low = message.lower()
    if "doesn't accept payment on delivery" in low or (
        "не принима" in low and "оплат" in low
    ):
        return YandexDeliveryError(
            f"{path}: этот ПВЗ не принимает оплату при получении. Выберите другой "
            "пункт или способ оплаты «Уже оплачено» (already_paid) в настройках "
            f"Яндекс Доставки [{code or 'validation_error'}]"
        )
    if "phone is invalid" in low or ("некорректн" in low and "телефон" in low):
        return YandexDeliveryError(
            f"{path}: некорректный телефон получателя. Нужен мобильный "
            f"+79XXXXXXXXX — попросите клиента прислать номер ещё раз "
            f"[{code or 'validation_error'}]"
        )
    return YandexDeliveryError(f"{path}: {r.status_code} {r.text[:300]}")


def base_url(is_test: bool) -> str:
    return TEST if is_test else PROD


def _mode(is_test: bool) -> str:
    return "тест" if is_test else "продакшен"


def to_kopecks(rub: float) -> int:
    """Рубли → копейки: все денежные поля Platform API принимают копейки."""
    return int(round(float(rub) * 100))


def price_to_rub(value: Any) -> float:
    """Цена оффера приходит строкой «192.15 RUB» — вытаскиваем рубли."""
    if isinstance(value, int | float):
        return float(value)
    parts = str(value or "").replace(",", ".").split()
    try:
        return float(parts[0]) if parts else 0.0
    except ValueError:
        return 0.0


async def _request(
    cfg: dict,
    method: str,
    path: str,
    *,
    json: dict | None = None,
    params: dict | None = None,
    raw: bool = False,
) -> Any:
    """`raw=True` — вернуть байты (ярлыки приходят application/pdf, а не JSON)."""
    token = sanitize_token(cfg.get("token"))
    if not token:
        raise YandexDeliveryError("не задан OAuth-токен")
    async with httpx.AsyncClient(timeout=60 if raw else 30) as client:
        r = await client.request(
            method,
            f"{base_url(cfg['is_test'])}{path}",
            headers={"Authorization": f"Bearer {token}", "Accept-Language": "ru"},
            json=json,
            params=params,
        )
    if r.status_code >= 400:
        raise _api_error(path, r)
    return r.content if raw else r.json()


# ── Геолокация и ПВЗ ───────────────────────────────────
def _place_query(text: str) -> str:
    return " ".join((text or "").lower().replace("ё", "е").replace(",", " ").split())


def _geo_id_value(raw: Any) -> int | None:
    try:
        value = int(raw)
    except (TypeError, ValueError):
        return None
    return value if value > 0 else None


def pick_geo_id(location: str, variants: list[dict]) -> int | None:
    """Не брать первый попавшийся вариант: «Томилино» не должно стать Москвой."""
    query = _place_query(location)
    scored: list[tuple[int, int]] = []
    for row in variants:
        geo_id = _geo_id_value(row.get("geo_id"))
        if geo_id is None:
            continue
        addr = _place_query(str(row.get("address") or ""))
        if query and addr == query:
            scored.append((3, geo_id))
        elif query and (query in addr or addr in query):
            scored.append((2, geo_id))
        elif query and any(tok in addr for tok in query.split() if len(tok) > 2):
            scored.append((1, geo_id))
    if scored:
        scored.sort(reverse=True)
        return scored[0][1]
    labeled = any(_place_query(str(row.get("address") or "")) for row in variants)
    if query and labeled:
        return None
    for row in variants:
        geo_id = _geo_id_value(row.get("geo_id"))
        if geo_id is not None:
            return geo_id
    return None


# Слова, по которым нельзя отличить один адрес от другого: «Большая Никитская улица» не должна
# находить «Большую Черёмушкинскую улицу». Название города отсекаем по частоте (см. ниже).
_GENERIC_WORDS = frozenset(
    """
    улица ул проспект пр-т просп переулок пер шоссе ш бульвар б-р площадь пл проезд
    набережная наб аллея тупик линия тракт микрорайон мкр район р-н квартал кв
    город гор поселок пос село деревня область обл край республика россия
    дом корпус корп строение стр владение вл литера лит
    большая большой большое малая малый малое новая новый новое старая старый старое
    верхняя верхний нижняя нижний средняя средний
    """.split()
)
# Слово есть в адресах большинства точек города — это сам город, а не улица.
_COMMON_SHARE = 0.6
_COMMON_MIN_POINTS = 3


def _words(text: str) -> list[str]:
    return re.findall(r"[a-zа-я0-9-]+", _place_query(text))


def _stem(word: str) -> str:
    # «Никитская» = «Никитской» = «Никитский»: падежи отличаются окончанием.
    return word[:-2] if len(word) >= 6 else word


def _point_words(point: dict) -> set[str]:
    return set(_words(f"{point.get('address') or ''} {point.get('name') or ''}"))


def _has_word(words: set[str], token: str) -> bool:
    stem = _stem(token)
    return any(w.startswith(stem) for w in words)


def _distinctive_tokens(query: str, points: list[dict]) -> list[str]:
    tokens = [
        t
        for t in dict.fromkeys(_words(query))
        if len(t) > 2 and not t.isdigit() and t not in _GENERIC_WORDS
    ]
    if len(points) < _COMMON_MIN_POINTS:
        return tokens
    vocab = [_point_words(p) for p in points]
    limit = _COMMON_SHARE * len(points)
    return [t for t in tokens if sum(_has_word(v, t) for v in vocab) <= limit]


def rank_by_address(points: list[dict], query: str) -> list[dict]:
    """Без координат: точки, в адресе которых есть отличительные слова запроса.

    Запрос из одного города («Казань») — список города как есть. Если улица из запроса
    не встречается ни в одной точке — пусто: лучше честно сказать «не нашёл», чем
    показать случайные «Большие … улицы» по всему городу.
    """
    tokens = _distinctive_tokens(query, points)
    if not tokens:
        return points
    scored = []
    for i, p in enumerate(points):
        words = _point_words(p)
        score = sum(_has_word(words, t) for t in tokens)
        if score:
            scored.append((-score, i, p))
    scored.sort(key=lambda row: row[:2])
    return [p for _, _, p in scored]


def _distance_km(origin: tuple[float, float], point: dict) -> float:
    lat, lon = point.get("latitude"), point.get("longitude")
    if lat is None or lon is None:
        return math.inf
    la1, lo1, la2, lo2 = map(math.radians, (*origin, float(lat), float(lon)))
    h = (
        math.sin((la2 - la1) / 2) ** 2
        + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    )
    return 12742 * math.asin(math.sqrt(h))


async def detect_geo_id(cfg: dict, location: str) -> int | None:
    """Адрес или его фрагмент → geo_id города (для фильтра списка ПВЗ)."""
    data = await _request(
        cfg, "POST", "/api/b2b/platform/location/detect", json={"location": location}
    )
    return pick_geo_id(location, data.get("variants") or [])


def _map_pickup_point(p: dict) -> dict:
    return {
        "id": str(p["id"]) if p.get("id") is not None else None,
        "name": p.get("name"),
        "address": (p.get("address") or {}).get("full_address"),
        "latitude": (p.get("position") or {}).get("latitude"),
        "longitude": (p.get("position") or {}).get("longitude"),
    }


# «Рядом со мной»: квадрат ±~15 км вокруг клиента и не дальше 30 км по прямой.
_NEARBY_LAT_DELTA = 0.15
_NEARBY_MAX_KM = 30.0


def _nearby_box(lat: float, lon: float) -> dict[str, dict[str, float]]:
    lon_delta = _NEARBY_LAT_DELTA / max(math.cos(math.radians(lat)), 0.1)
    return {
        "latitude": {"from": lat - _NEARBY_LAT_DELTA, "to": lat + _NEARBY_LAT_DELTA},
        "longitude": {"from": lon - lon_delta, "to": lon + lon_delta},
    }


def _nearest(points: list[dict], origin: tuple[float, float], limit: int) -> list[dict]:
    """Список API не упорядочен — без сортировки «первые N» разбросаны по городу."""
    ranked = sorted(((_distance_km(origin, p), p) for p in points), key=lambda row: row[0])
    return [
        {**p, "distance_km": round(km, 2) if math.isfinite(km) else None}
        for km, p in ranked[:limit]
    ]


async def _points_near(
    cfg: dict, base: dict[str, Any], origin: tuple[float, float], limit: int
) -> list[dict]:
    """Точки вокруг координат клиента, без города.

    Если API не примет фильтр по координатам — пусто (бот спросит город); если
    проигнорирует его — всё равно отсекаем дальние точки по расстоянию.
    """
    body = {**base, **_nearby_box(*origin)}
    try:
        data = await _request(cfg, "POST", "/api/b2b/platform/pickup-points/list", json=body)
    except YandexDeliveryError as e:
        log.warning("ПВЗ по координатам недоступны: %s", e)
        return []
    points = [_map_pickup_point(p) for p in data.get("points") or [] if p.get("id") is not None]
    near = [
        p
        for p in _nearest(points, origin, len(points))
        if p["distance_km"] is not None and p["distance_km"] <= _NEARBY_MAX_KM
    ]
    return near[:limit]


async def pickup_points(
    cfg: dict,
    *,
    location: str | None = None,
    geo_id: int | None = None,
    limit: int = 50,
    dropoff: bool = False,
    latitude: float | None = None,
    longitude: float | None = None,
) -> list[dict]:
    """ПВЗ города. Пустое тело API = вся Россия — без geo_id так не запрашиваем.

    `dropoff=True` — точки, куда отправитель (юрлицо/ИП) сам сдаёт посылки: их id идёт в
    `source.platform_station` вместо склада, тогда график забора в ЛК не нужен.
    `latitude`/`longitude` — геопозиция клиента: ближайшие точки по расстоянию
    (без `location` — вокруг этой точки, с `location` — внутри названного города).
    """
    query = (location or "").strip()
    base: dict[str, Any] = {"available_for_dropoff": True} if dropoff else {"type": "pickup_point"}
    sent = (latitude, longitude) if latitude is not None and longitude is not None else None
    resolved = _geo_id_value(geo_id)
    if sent and not query and resolved is None:
        return await _points_near(cfg, base, sent, limit)
    if resolved is None and query:
        resolved = await detect_geo_id(cfg, query)
    if query and resolved is None:
        return []
    body = dict(base)
    if resolved is not None:
        body["geo_id"] = resolved
    data = await _request(cfg, "POST", "/api/b2b/platform/pickup-points/list", json=body)
    points = [_map_pickup_point(p) for p in data.get("points") or [] if p.get("id") is not None]
    origin = sent or (await _try_geocode(cfg, query) if query else None)
    if origin:
        return _nearest(points, origin, limit)
    if not query:
        return points[:limit]
    return rank_by_address(points, query)[:limit]


async def geocode(apikey: str, address: str) -> tuple[float, float]:
    """Адрес → (широта, долгота). Нужен только для курьера до двери."""
    key = sanitize_token(apikey)
    if not key:
        raise YandexDeliveryError("не задан API-ключ Геокодера")
    if _looks_like_delivery_oauth(key):
        raise YandexDeliveryError(
            "в поле Геокодера вставлен OAuth-токен Доставки. Нужен отдельный ключ "
            "«JavaScript API и HTTP Геокодер» из Кабинета разработчика "
            "(developer.tech.yandex.ru), UUID вида xxxxxxxx-xxxx-xxxx-xxxx-xxxxxxxxxxxx"
        )
    # Ключ Геокодера привязан к IPv4 сервера. У geocode-maps.yandex.ru есть AAAA, а контейнеры
    # с IPv6 (нужен Telegram-боту) вышли бы с другого адреса — и получили бы 403.
    async with httpx.AsyncClient(
        timeout=20, transport=httpx.AsyncHTTPTransport(local_address="0.0.0.0")
    ) as client:
        r = await client.get(
            GEOCODER,
            params={
                "apikey": key,
                "geocode": address,
                "format": "json",
                "lang": "ru_RU",
                "results": 1,
            },
        )
    if r.status_code == 403:
        raise YandexDeliveryError(
            "Геокодер отклонил ключ (403 Invalid api key). Нужен ключ сервиса "
            "«JavaScript API и HTTP Геокодер» с developer.tech.yandex.ru, не OAuth "
            "Доставки. Если в кабинете ограничение по IP — добавьте IPv4 этого сервера"
        )
    if r.status_code >= 400:
        raise YandexDeliveryError(f"Геокодер: {r.status_code} {r.text[:200]}")
    try:
        members = r.json()["response"]["GeoObjectCollection"]["featureMember"]
        lon, lat = members[0]["GeoObject"]["Point"]["pos"].split()  # «долгота широта»
    except (KeyError, IndexError, ValueError) as e:
        raise YandexDeliveryError(f"Геокодер не нашёл координаты для «{address}»") from e
    return float(lat), float(lon)


async def _try_geocode(cfg: dict, address: str) -> tuple[float, float] | None:
    """Геокодер необязателен: без ключа или при отказе возвращаем None, не роняя заказ."""
    apikey = (cfg.get("geocoder_apikey") or "").strip()
    if not apikey or not address:
        return None
    try:
        return await geocode(apikey, address)
    except YandexDeliveryError as e:
        log.warning("Геокодер Яндекса недоступен: %s", e)
        return None


async def resolve_door_location(
    cfg: dict,
    *,
    address: str | None,
    latitude: float | None = None,
    longitude: float | None = None,
) -> tuple[float | None, float | None, int | None]:
    """Координаты Геокодера — по возможности; иначе geo_id Доставки и адрес в details."""
    lat, lon = latitude, longitude
    if lat is None and lon is None and address:
        lat, lon = await _try_geocode(cfg, address) or (None, None)
    geo_id = None
    if address:
        try:
            geo_id = await detect_geo_id(cfg, address)
        except YandexDeliveryError:
            geo_id = None
    return lat, lon, geo_id


# ── Сборка заявки ──────────────────────────────────────
def _interval_utc(delay_hours: int) -> dict[str, str]:
    start = (datetime.now(UTC) + timedelta(hours=delay_hours)).replace(
        minute=0, second=0, microsecond=0
    )
    return {
        "from": start.strftime(_TS),
        "to": (start + timedelta(hours=PICKUP_WINDOW_HOURS)).strftime(_TS),
    }


def _destination(
    *,
    pickup_point_id: str | None,
    address: str | None,
    latitude: float | None,
    longitude: float | None,
    geo_id: int | None = None,
) -> dict:
    if pickup_point_id:
        return {
            "type": "platform_station",
            "platform_station": {"platform_id": pickup_point_id},
        }
    details: dict[str, Any] = {}
    if address:
        details["full_address"] = address
    if geo_id is not None:
        details["geoId"] = geo_id
    if latitude is not None and longitude is not None:
        loc: dict[str, Any] = {"latitude": latitude, "longitude": longitude}
        if details:
            loc["details"] = details
        return {"type": "custom_location", "custom_location": loc}
    if details.get("full_address"):
        return {"type": "custom_location", "custom_location": {"details": details}}
    raise YandexDeliveryError("укажите ПВЗ или адрес доставки")


def build_request(
    cfg: dict,
    *,
    order_id: int,
    item_price_rub: float,
    recipient_name: str,
    recipient_phone: str,
    pickup_point_id: str | None = None,
    address: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    geo_id: int | None = None,
) -> dict:
    """Тело заявки — одинаковое для offers/create и request/create."""
    if not cfg.get("platform_station_id"):
        raise YandexDeliveryError("не задан ID склада отправителя (platform_station_id)")
    barcode = f"casetop-{order_id}"
    dx, dy, dz = BOX_CM
    # ФИО клиент присылает как одну строку; last_name в заявке обязателен, поэтому
    # при одном слове ставим прочерк — так делают формы доставки.
    first, _, last = (recipient_name or "").strip().partition(" ")
    price_kop = to_kopecks(item_price_rub)
    body: dict[str, Any] = {
        "info": {"operator_request_id": barcode},
        "source": {
            "platform_station": {"platform_id": cfg["platform_station_id"]},
            "interval_utc": _interval_utc(cfg["pickup_delay_hours"]),
        },
        "destination": _destination(
            pickup_point_id=pickup_point_id,
            address=address,
            latitude=latitude,
            longitude=longitude,
            geo_id=geo_id,
        ),
        "items": [
            {
                "count": 1,
                "name": "Чехол для смартфона",
                "article": str(order_id),
                "billing_details": {
                    "unit_price": price_kop,
                    "assessed_unit_price": price_kop,
                    "nds": cfg["nds"],
                },
                "physical_dims": {"dx": dx, "dy": dy, "dz": dz},
                "place_barcode": barcode,
            }
        ],
        "places": [
            {
                "barcode": barcode,
                "physical_dims": {"weight_gross": cfg["weight"], "dx": dx, "dy": dy, "dz": dz},
            }
        ],
        "billing_info": {
            "payment_method": resolve_payment_method(cfg, pickup_point_id=pickup_point_id)
        },
        "recipient_info": {
            "first_name": first or "Получатель",
            "last_name": last or "—",
            "phone": normalize_phone(recipient_phone, mobile=True),
        },
        "last_mile_policy": "self_pickup" if pickup_point_id else cfg["last_mile_policy"],
    }
    if cfg.get("merchant_id"):
        body["info"]["merchant_id"] = cfg["merchant_id"]
    return body


# ── Офферы и заказ ─────────────────────────────────────
async def offers_create(cfg: dict, body: dict) -> list[dict]:
    """Варианты доставки с ценой. `delivery_cost` — стоимость доставки с НДС.

    `total_cost` (pricing_total) включает комиссию за приём платежа получателем —
    берём его только для справки, клиенту выставляем `delivery_cost`.
    """
    data = await _request(cfg, "POST", "/api/b2b/platform/offers/create", json=body)
    offers = []
    for o in data.get("offers") or []:
        d = o.get("offer_details") or {}
        interval = d.get("delivery_interval") or {}
        offers.append(
            {
                "offer_id": o.get("offer_id"),
                "expires_at": o.get("expires_at"),
                "delivery_cost": price_to_rub(d.get("pricing")),
                "total_cost": price_to_rub(d.get("pricing_total")),
                "delivery_from": interval.get("min"),
                "delivery_to": interval.get("max"),
                "policy": interval.get("policy"),
            }
        )
    if not offers:
        raise YandexDeliveryError("Яндекс не предложил вариантов доставки по этим данным")
    return offers


async def offers_confirm(cfg: dict, offer_id: str) -> str:
    """Забронировать оффер → id заказа в платформе (request_id)."""
    data = await _request(
        cfg, "POST", "/api/b2b/platform/offers/confirm", json={"offer_id": offer_id}
    )
    request_id = data.get("request_id")
    if not request_id:
        raise YandexDeliveryError("не получили request_id при подтверждении оффера")
    return str(request_id)


async def request_info(cfg: dict, request_id: str) -> dict:
    """Статус заказа, номер у оператора и ссылка на трекинг для получателя."""
    data = await _request(
        cfg, "GET", "/api/b2b/platform/request/info", params={"request_id": request_id}
    )
    state = data.get("state") or {}
    return {
        "request_id": data.get("request_id"),
        "status": state.get("status"),
        "description": state.get("description"),
        "courier_order_id": data.get("courier_order_id"),
        "sharing_url": data.get("sharing_url"),
    }


# ── Статусы платформы ──────────────────────────────────
# Берём только «жирные» вехи статусной модели (док: api/other-day/status-model) плюс
# те статусы детализации, которые для клиента означают то же самое. Детализация
# внутри сортировочного центра клиенту не интересна — она не меняет наш статус.
DELIVERED_STATUSES = frozenset(
    {
        "DELIVERY_DELIVERED",  # вручён клиенту / выдан в ПВЗ
        "PARTICULARLY_DELIVERED",  # частичная выдача — для нас заказ из одной позиции
        "DELIVERY_TRANSMITTED_TO_RECIPIENT",  # «выдан получателю» — то же событие, деталь
    }
)
SHIPPED_STATUSES = frozenset(
    {
        "SORTING_CENTER_AT_START",  # поступил в точку приёма — посылка уже не у нас
        "SORTING_CENTER_PREPARED",
        "SORTING_CENTER_TRANSMITTED",
        "DELIVERY_AT_START",
        "DELIVERY_AT_START_SORT",
        "DELIVERY_TRANSPORTATION",  # едет в ПВЗ
        "DELIVERY_TRANSPORTATION_RECIPIENT",  # едет к получателю
        "DELIVERY_ARRIVED_PICKUP_POINT",  # доставлен в ПВЗ, ждёт получателя
    }
)


def map_status(status: str | None) -> str | None:
    """Статус платформы → «shipped» / «delivered» / None (ничего не менять).

    `CANCELLED` намеренно не отменяет наш заказ: у нас с ним связаны оплаты и
    возврат балванки на склад — это решение оператора, а не автомата.
    """
    code = (status or "").upper()
    if code in DELIVERED_STATUSES:
        return "delivered"
    if code in SHIPPED_STATUSES:
        return "shipped"
    return None


# Склад отгрузки по умолчанию. Kit CreateWarehouse принимает только title —
# адрес для Доставки уходит в Platform API `warehouses/create`.
TOMILINO_WAREHOUSE = {
    "client_warehouse_id": "tomilino-garshina-3",
    "name": "Томилино, Гаршина 3",
    "full_address": "Россия, Московская область, Томилино, улица Гаршина, 3",
    "city": "Томилино",
    "country": "Россия",
    "region": "Московская область",
    "street": "улица Гаршина",
    "house": "3",
    "postal_code": "140070",
    # БЦ «Звёздный»; Геокодер при наличии ключа уточнит точку.
    "latitude": 55.5574,
    "longitude": 37.9476,
}


# ── Отмена, ярлыки, склады ─────────────────────────────
async def cancel(cfg: dict, request_id: str) -> dict:
    """Отменить заявку. Курьерскую — до статуса DELIVERY_TRANSPORTATION_RECIPIENT."""
    data = await _request(
        cfg, "POST", "/api/b2b/platform/request/cancel", json={"request_id": request_id}
    )
    return {
        "status": data.get("status"),
        "reason": data.get("reason"),
        "description": data.get("description"),
    }


async def generate_label(cfg: dict, request_id: str, *, size_mm: str = "210x297") -> bytes:
    """PDF-ярлык на посылку. Без него посылку не примут на отгрузке."""
    return await _request(
        cfg,
        "POST",
        "/api/b2b/platform/request/generate-labels",
        json={
            "request_ids": [request_id],
            "generate_type": "one",
            "label_size_mm": size_mm,
            "language": "ru",
        },
        raw=True,
    )


def _split_person_name(name: str) -> tuple[str, str]:
    first, _, last = (name or "").strip().partition(" ")
    return first or "Отправитель", last or "—"


def build_warehouse_body(
    *,
    name: str,
    client_warehouse_id: str,
    latitude: float,
    longitude: float,
    city: str,
    house: str,
    phone: str,
    street: str | None = None,
    country: str = "Россия",
    region: str | None = None,
    postal_code: str | None = None,
    geo_id: int | None = None,
    contact_name: str | None = None,
    email: str | None = None,
    merchant_id: str | None = None,
    comment: str | None = None,
) -> dict[str, Any]:
    """Тело `warehouses/create`. Телефон обязателен, координаты — тоже."""
    phone = normalize_phone(phone)
    if not phone:
        raise YandexDeliveryError("для склада нужен телефон отправителя")
    first, last = _split_person_name(contact_name or "")
    address: dict[str, Any] = {
        "city": city,
        "country": country,
        "house": house,
    }
    if street:
        address["street"] = street
    if region:
        address["region"] = region
    if postal_code:
        address["postal_code"] = postal_code
    if geo_id is not None:
        address["geo_id"] = geo_id
    location: dict[str, Any] = {
        "coordinates": {"latitude": latitude, "longitude": longitude},
        "address": address,
    }
    if comment:
        location["comment"] = comment
    contact: dict[str, Any] = {
        "first_name": first,
        "last_name": last,
        "phone": phone,
    }
    if email:
        contact["email"] = email
    body: dict[str, Any] = {
        "client_warehouse_id": client_warehouse_id,
        "name": name,
        "location": location,
        "contact": contact,
    }
    if merchant_id:
        body["merchant_id"] = merchant_id
    return body


def _warehouse_row(w: dict) -> dict:
    addr = ((w.get("location") or {}).get("address")) or {}
    return {
        "station_id": w.get("station_id"),
        "client_warehouse_id": w.get("client_warehouse_id"),
        "name": w.get("name"),
        "city": addr.get("city"),
        "street": addr.get("street"),
        "house": addr.get("house"),
    }


def _unknown_merchant(err: YandexDeliveryError) -> bool:
    """Чужой merchant_id: токен уже определяет магазин, поле нужно только субагентам."""
    text = str(err).lower()
    return "merchant not found" in text or "merchant_not_found" in text


async def warehouses(cfg: dict) -> list[dict]:
    """Склады отправителя: отсюда берётся `platform_station_id` для заявки."""
    body: dict[str, Any] = {"filter": {}}
    if cfg.get("merchant_id"):
        body["filter"]["merchant_id"] = cfg["merchant_id"]
    try:
        data = await _request(cfg, "POST", "/api/b2b/platform/warehouses/list", json=body)
    except YandexDeliveryError as e:
        if body["filter"].get("merchant_id") and _unknown_merchant(e):
            data = await _request(
                cfg, "POST", "/api/b2b/platform/warehouses/list", json={"filter": {}}
            )
        else:
            raise
    return [_warehouse_row(w) for w in data.get("warehouses") or []]


def _same_warehouse(row: dict, wanted: dict) -> bool:
    if row.get("client_warehouse_id") and row["client_warehouse_id"] == wanted.get(
        "client_warehouse_id"
    ):
        return True
    if row.get("name") and row["name"] == wanted.get("name"):
        return True
    return (
        (row.get("city") or "") == (wanted.get("city") or "")
        and (row.get("street") or "") == (wanted.get("street") or "")
        and (row.get("house") or "") == (wanted.get("house") or "")
        and bool(row.get("city") and row.get("house"))
    )


async def create_warehouse(cfg: dict, body: dict) -> str:
    """Создать склад отправителя. Ответ — `station_id` (= platform_station_id)."""
    try:
        data = await _request(cfg, "POST", "/api/b2b/platform/warehouses/create", json=body)
    except YandexDeliveryError as e:
        if body.get("merchant_id") and _unknown_merchant(e):
            data = await _request(
                cfg,
                "POST",
                "/api/b2b/platform/warehouses/create",
                json={k: v for k, v in body.items() if k != "merchant_id"},
            )
        else:
            raise
    station_id = data.get("station_id")
    if not station_id:
        raise YandexDeliveryError("не получили station_id при создании склада")
    return str(station_id)


async def resolve_warehouse_geo(
    cfg: dict, *, address: str, latitude: float, longitude: float
) -> tuple[float, float, int | None]:
    """Координаты + geo_id города. Без ключа Геокодера остаются запасные координаты."""
    # Склад уже знает точку (БЦ «Звёздный») — битый ключ Геокодера не блокирует warehouses/create.
    lat, lon = await _try_geocode(cfg, address) or (latitude, longitude)
    try:
        geo_id = await detect_geo_id(cfg, address)
    except YandexDeliveryError:
        geo_id = None
    return lat, lon, geo_id


async def ensure_warehouse(
    cfg: dict,
    *,
    name: str,
    client_warehouse_id: str,
    city: str,
    house: str,
    phone: str,
    street: str | None = None,
    full_address: str | None = None,
    country: str = "Россия",
    region: str | None = None,
    postal_code: str | None = None,
    latitude: float | None = None,
    longitude: float | None = None,
    contact_name: str | None = None,
    email: str | None = None,
) -> tuple[str, bool]:
    """Вернуть station_id существующего склада или создать новый.

    Второй элемент — True, если склад уже был в Яндексе (повторно не создаём).
    """
    wanted = {
        "client_warehouse_id": client_warehouse_id,
        "name": name,
        "city": city,
        "street": street,
        "house": house,
    }
    try:
        found = await warehouses(cfg)
    except YandexDeliveryError:
        found = []
    for row in found:
        if _same_warehouse(row, wanted) and row.get("station_id"):
            return str(row["station_id"]), True

    lat = latitude if latitude is not None else TOMILINO_WAREHOUSE["latitude"]
    lon = longitude if longitude is not None else TOMILINO_WAREHOUSE["longitude"]
    query = full_address or ", ".join(p for p in (country, region, city, street, house) if p)
    lat, lon, geo_id = await resolve_warehouse_geo(cfg, address=query, latitude=lat, longitude=lon)
    body = build_warehouse_body(
        name=name,
        client_warehouse_id=client_warehouse_id,
        latitude=lat,
        longitude=lon,
        city=city,
        house=house,
        phone=phone,
        street=street,
        country=country,
        region=region,
        postal_code=postal_code,
        geo_id=geo_id,
        contact_name=contact_name,
        email=email,
        merchant_id=cfg.get("merchant_id"),
        comment=query,
    )
    return await create_warehouse(cfg, body), False


async def check_connection(cfg: dict) -> tuple[bool, str]:
    """Проба связи без побочных эффектов.

    Токен проверяем `location/detect`: он нужен любой интеграции.
    `warehouses/list` для этого не годится — раздел складов открыт не всякому
    токену и отвечает 401 даже на рабочих кредах. Если текущий хост отвечает 401,
    пробуем другой: токен из ЛК живёт только на продакшене, тестовый из
    документации — только на b2b.taxi.tst.yandex.net. Склады показываем сверх
    того, если доступ есть: их `station_id` нужен в настройках.
    """
    cfg = {**cfg, "token": sanitize_token(cfg.get("token"))}
    mode = _mode(cfg["is_test"])
    try:
        await detect_geo_id(cfg, "Москва")
    except YandexDeliveryError as e:
        detail = str(e)[:160]
        if "401" not in detail:
            return False, f"токен отклонён ({mode}): {detail}"
        other = {**cfg, "is_test": not cfg["is_test"]}
        try:
            await detect_geo_id(other, "Москва")
        except YandexDeliveryError:
            hint = (
                ". В тестовом режиме нужен тестовый токен из документации API — "
                "токен из ЛК действует только на продакшене"
                if cfg["is_test"]
                else ". На продакшене нужен токен из ЛК Доставки, не тестовый из документации"
            )
            return False, f"токен отклонён ({mode}): {detail}{hint}"
        other_mode = _mode(other["is_test"])
        return False, (
            f"токен отклонён ({mode}), но принят на {other_mode}. "
            f"Переключите «Тестовый режим» на {other_mode} — токен из ЛК и "
            "тестовый токен из документации работают на разных хостах"
        )

    try:
        found = await warehouses(cfg)
    except YandexDeliveryError:
        # Нет доступа к разделу складов — на саму доставку это не влияет.
        return True, f"связь есть, токен принят ({mode}). ID склада возьмите в ЛК Доставки"
    if not found:
        return True, f"токен принят ({mode}), но складов нет — создайте склад в ЛК Доставки"
    listed = ", ".join(f"{w['name'] or '—'} [{w['station_id']}]" for w in found[:5])
    return True, f"связь есть, токен принят ({mode}). Склады: {listed}"
