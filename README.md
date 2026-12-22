# Re:Prompt

[![tests](https://github.com/vegas007gof/re-prompt/actions/workflows/tests.yml/badge.svg)](https://github.com/vegas007gof/re-prompt/actions/workflows/tests.yml)

Telegram-бот, который превращает фото-референс в промпт для Midjourney, Flux/SDXL и Kling/Runway.

![Пример диалога](docs/telegram-preview.png)

<sub>Макет интерфейса. С ключом Gemini бот разбирает присланное фото; в demo-режиме возвращает этот пример.</sub>

## Зачем

Увидел кадр, но не знаешь, как описать его модели? Пришли фото боту: он разберёт сцену, свет, ракурс и стиль и соберёт готовый промпт на английском. Один анализ даёт три варианта: для Midjourney, Flux/SDXL и Kling/Runway.

Бот работает с картинкой: сразу отдаёт результат в нужном формате и показывает, что именно он увидел. Пользователю не нужно писать промпт с нуля.

Подробнее о логике продукта, метриках и плане проверки — в [продуктовом кейсе](docs/PRODUCT.md).

## Как работает

1. Пользователь отправляет фото.
2. Бот скачивает картинку и отдаёт её в Gemini вместе с системным промптом.
3. Модель возвращает JSON: описание на русском и три промпта на английском.
4. Ответ проверяется Pydantic, сохраняется в SQLite и превращается в сообщение Telegram.
5. Кнопки под сообщением переключают модель. Повторный запрос к Gemini не нужен: все три промпта уже в базе.

```mermaid
flowchart LR
    U[Пользователь] -->|фото| TG[Telegram]
    TG --> B[aiogram: сценарии]
    B -->|фото и системный промпт| G[Gemini Vision]
    G -->|JSON: описание и три промпта| B
    B --> DB[(SQLite: лимиты, история, события)]
    B -->|ответ и кнопки| TG
    TG --> U
```

## Что умеет

- разбирает фото: субъект, композиция, свет, камера, стиль;
- собирает промпты для Midjourney, Flux/SDXL и Kling/Runway;
- переключает модель без повторного анализа;
- ведёт дневной лимит, историю и статистику для администратора;
- работает в demo-режиме, если ключ Gemini ещё не добавлен;
- не сохраняет фото: в базе остаются только промпты и счётчики.

## Стек

Python 3.12, aiogram 3, google-genai, SQLite, Pillow, Pydantic, pytest, ruff.

## Быстрый старт

Нужны Python 3.11+ и токен Telegram-бота. Для настоящего анализа — ключ Gemini. Без него бот запустится в demo-режиме.

```bash
git clone https://github.com/vegas007gof/re-prompt.git
cd re-prompt

python -m venv .venv

# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env
```

Заполни `.env`:

- `BOT_TOKEN` — токен из [@BotFather](https://t.me/BotFather), команда `/newbot`;
- `GEMINI_API_KEY` — ключ из [Google AI Studio](https://aistudio.google.com/app/apikey);
- `ADMIN_IDS` — свой Telegram ID, если нужна команда `/stats` (можно узнать через @userinfobot).

Запуск:

```bash
python -m bot.main
```

Боту нужен доступ к `api.telegram.org` и `generativelanguage.googleapis.com`. Первый запуск создаст базу в `data/bot.sqlite3`.

### Demo-режим

Если `GEMINI_API_KEY` пустой, бот автоматически включает demo-режим: интерфейс, лимиты, история и кнопки работают, но вместо анализа фото показывается заготовленный пример. `DEMO_MODE=true` включает этот режим принудительно, даже когда ключ указан.

## Переменные окружения

| Переменная | Что делает | По умолчанию |
| --- | --- | --- |
| `BOT_TOKEN` | Токен Telegram-бота | — |
| `GEMINI_API_KEY` | Ключ Gemini для анализа фото | — |
| `GEMINI_MODEL` | Модель Gemini | `gemini-3.1-flash-lite` |
| `DEMO_MODE` | Принудительный demo-режим | `false` |
| `DAILY_LIMIT` | Разборов в день на пользователя | `5` |
| `DB_PATH` | Путь к SQLite-базе | `data/bot.sqlite3` |
| `ADMIN_IDS` | Telegram ID администраторов через запятую | — |

## Команды бота

- `/start` — начать;
- `/help` — как это работает;
- `/history` — последние пять разборов;
- `/stats` — статистика, доступна администраторам.

## Docker

```bash
cp .env.example .env
# заполни .env
docker compose up -d --build
```

База лежит в `./data` и переживает перезапуск контейнера.

## Тесты

```bash
pip install -r requirements-dev.txt
pytest -q
ruff check .
```

Тесты покрывают парсинг ответа Gemini, форматирование, SQLite и сценарий бота: отправку фото, переключение модели, лимит, историю и `/stats`. Сценарий идёт через `aiogram.test` — поддельный Telegram, поэтому сеть для тестов не нужен.

## Структура

```text
bot/
  main.py             запуск, polling, команды бота
  handlers.py         сценарии Telegram
  config.py           настройки из .env
  services/
    ai.py             Gemini Vision, demo-провайдер, системный промпт
    schema.py         Pydantic-модель ответа и парсинг JSON
    analysis.py       сервис анализа и соотношение сторон
    db.py             SQLite: пользователи, лимиты, история, события
    formatting.py     сообщения и inline-кнопки
tests/                тесты парсинга, форматирования и базы
docs/                 пример диалога, референс и продуктовый кейс
```

## Ограничения и планы

- Бот делает только одну задачу: фото → промпт. Генерация картинки и видео остаётся в моделях, для которых собран промпт.
- Сейчас используется long polling и SQLite. Для роста нужно перейти на webhook, Postgres и очередь.
- В demo-режиме ответ фиксированный. Настоящий разбор включается ключом Gemini.
- Дальше: кнопка «перегенерировать», сохранение любимых промптов, пресеты стилей, оплата дополнительных генераций и A/B-тест формулировок.

## Лицензия

MIT.

Изображение для примера сгенерировано через Pollinations (Flux).
