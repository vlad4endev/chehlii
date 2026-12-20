# API уведомлений о непрочитанных сообщениях

Для своего Telegram-бота: он раз в 30–60 секунд спрашивает у backend, пришли ли
новые сообщения от клиентов (TG и MAX), и присылает вам уведомление.

## Настройка

1. Придумайте длинный случайный токен, например `openssl rand -hex 32`.
2. Пропишите его на сервере в `.env.server`: `NOTIFY_API_TOKEN=<токен>` и перезапустите backend.
   Пока токен не задан, эндпоинт отвечает `503` — он выключен.
3. Тот же токен — в настройки вашего бота.

Токен даёт **только чтение** этой сводки: имя клиента и превью сообщения.
Внутренний `INTERNAL_API_TOKEN` вашему боту не нужен и давать его не стоит.

## Запрос

```
GET https://<ваш-домен>/api/v1/notify/unread?after_id=<курсор>
Authorization: Bearer <NOTIFY_API_TOKEN>
```

| Параметр   | Что значит |
|------------|-----------|
| `after_id` | `cursor` из прошлого ответа. Без него — только счётчики и стартовый курсор, старые сообщения не возвращаются (чтобы не завалить чат при первом запуске). |
| `limit`    | Сколько новых сообщений вернуть за раз, 1–50 (по умолчанию 50). Если сообщений больше — `cursor` укажет на последнее отданное, остальные придут следующим запросом. |

## Ответ

```json
{
  "unread": 3,
  "waiting": 2,
  "cursor": 1842,
  "new_messages": [
    {
      "id": 1842,
      "thread_id": 57,
      "client_name": "Мария",
      "channel": "max",
      "preview": "есть на 14 про макс?",
      "created_at": "2026-12-20T20:57:38Z",
      "admin_path": "/admin/consult?id=57"
    }
  ]
}
```

- `unread` — всего непрочитанных сообщений в открытых диалогах; `waiting` — сколько диалогов ждут ответа.
- `new_messages` — реплики клиентов после `after_id`, **которые ещё не прочитаны**. Если админ уже открыл диалог или ответил, сообщение сюда не попадёт.
- `admin_path` — путь в админке; добавьте к нему свой домен, чтобы получилась ссылка.
- `preview` — текст до 140 символов или «Фото» / «Видео» / «Голосовое» / «Файл» / «2 вложения».

Ошибки: `401` — неверный токен, `503` — `NOTIFY_API_TOKEN` не задан на сервере.

## Пример для бота (Python, httpx)

Курсор храните между перезапусками (файл, Redis, БД) — иначе после рестарта
бот просто начнёт с текущего момента, без повторов.

```python
import asyncio
import html

import httpx

API = "https://<ваш-домен>/api/v1/notify/unread"
SITE = "https://<ваш-домен>"
NOTIFY_TOKEN = "..."      # NOTIFY_API_TOKEN
TG_TOKEN = "..."          # токен вашего бота
CHAT_ID = 123456789       # куда слать уведомления
CHANNEL = {"tg": "Telegram", "max": "MAX"}


async def poll() -> None:
    cursor: int | None = None  # загрузите сохранённый
    async with httpx.AsyncClient(timeout=15) as http:
        while True:
            try:
                params = {} if cursor is None else {"after_id": cursor}
                r = await http.get(
                    API, params=params, headers={"Authorization": f"Bearer {NOTIFY_TOKEN}"}
                )
                r.raise_for_status()
                data = r.json()
                for m in data["new_messages"]:
                    text = (
                        f"💬 <b>{html.escape(m['client_name'])}</b> "
                        f"({CHANNEL.get(m['channel'], m['channel'])})\n"
                        f"{html.escape(m['preview'])}\n"
                        f"<a href=\"{SITE}{m['admin_path']}\">Открыть диалог</a> · "
                        f"непрочитанных: {data['unread']}"
                    )
                    await http.post(
                        f"https://api.telegram.org/bot{TG_TOKEN}/sendMessage",
                        json={"chat_id": CHAT_ID, "text": text, "parse_mode": "HTML"},
                    )
                cursor = data["cursor"]  # сохраните
            except httpx.HTTPError as e:
                print("notify poll failed:", e)
            await asyncio.sleep(30)


asyncio.run(poll())
```
