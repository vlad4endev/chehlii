# Боты

Один backend обслуживает все платформы. Ядро (`core/`) канал-независимо; `tg/` и `max/`
— тонкие адаптеры ввода/вывода. Оплата, статусы и данные приходят из backend.

```
bots/
├── core/       общий FSM-сценарий, тексты из БД, клиент backend
├── tg/         aiogram 3, приём выбора через web_app_data
├── max/        maxapi, приём выбора через backend (deep-link order_<id>)
├── run.py      точка входа Telegram   (python -m bots.run)
└── run_max.py  точка входа MAX        (python -m bots.run_max)
```

## Запуск локально

```bash
python -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
# секреты — в bots/.env (см. ниже)
python -m bots.run       # Telegram
python -m bots.run_max   # MAX
```

## Переменные окружения (`bots/.env`)

| Переменная | Назначение |
|---|---|
| `TG_BOT_TOKEN` | токен Telegram-бота (@BotFather) |
| `MAX_BOT_TOKEN` | токен MAX-бота (@MasterBot) — нужен для `run_max` |
| `MAX_BOT_USERNAME` | username MAX-бота (для кнопки «Каталог» → мини-приложение) |
| `BACKEND_URL` | адрес единого API (по умолчанию `http://localhost:8000/api/v1`) |
| `WEBAPP_URL` | публичный HTTPS-URL мини-приложения (Telegram WebApp) |
| `REDIS_URL` | Redis для FSM Telegram и MAX (`redis://localhost:6379/1`) |

## Отличия канала MAX (по итогам spike, см. `docs/MAX_SPIKE.md`)

Сценарий тот же, что в Telegram: меню → каталог → контакт → подтверждение →
имя/материалы → предоплата → макет → остаток → доставка → консультация.

- **Контакт (R1):** кнопка «Поделиться контактом» + текст `+7XXXXXXXXXX` (в Telegram
  тоже принимается текст — паритет).
- **Выбор из мини-приложения (R2):** в MAX нет `WebApp.sendData`. Мини-приложение
  создаёт заказ через backend и открывает бота с deep-link `order_<id>`; бот
  подхватывает заказ по id и показывает подтверждение.
- **FSM:** Redis (`key_prefix=maxbot`), сценарии из админки применяются сразу при
  доставке outbox — как у Telegram.
- **Клавиатуры:** inline-вложения (reply-клавиатур нет). Каталог — `OpenApp`
  (нужен `MAX_BOT_USERNAME`). Клики по кнопкам шлют новое сообщение и не
  редактируют предыдущие блоки сценария.
- **Публикация:** через верифицированные юрлица РФ.

## Docker

`Dockerfile` по умолчанию запускает Telegram (`bots.run`). Для MAX в compose добавляется
второй сервис с `command: python -m bots.run_max`.

## Возврат к заказу (`core/resume.py`)

Шаг сценария хранится в Redis и стирается на `/start`, а заказ живёт в базе. Если клиент
удалил чат или сменил устройство, бот восстанавливает шаг **по статусу заказа**:

- `/start` без параметров: после приветствия бот показывает незавершённые заказы с кнопкой
  «▶️ Продолжить заказ #N»;
- кнопка меню «📋 Мои заказы» (была «💳 Мои оплаты», старая подпись тоже работает)
  выводит те же заказы в любой момент.

| Статус | Что делает «Продолжить» |
|---|---|
| черновик (`case_confirmed` и ранее) | снова подтверждение заказа → материалы / оплата |
| `materials_submitted`, `prepayment_issued` | ссылка на предоплату |
| `mockup_approval`, `postpayment_issued` | ссылка на остаток |
| `mockup_sent` | макет с кнопками приходит заново (`POST /orders/{id}/resend-mockup`) |
| `postpayment_paid` … `delivery_payment` | «Оформить доставку» |
| `shipped` | трек-номер |
| у дизайнера / оплата получена | объясняем, что делать ничего не нужно |

Заказ открывается, только если он есть в списке активных заказов этого клиента:
чужой id из callback ничего не покажет.
