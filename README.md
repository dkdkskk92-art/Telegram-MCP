# Амина — Telegram AI

Новый проект для существующего Telegram-бота **@AminaSuperAi**. Проект написан на Python, использует aiogram 3, SQLite и OpenAI-compatible API OmniRoute.

## Что уже реализовано

- Telegram long polling через Bot API (не авторизация в личном аккаунте).
- Диалог с ИИ через OmniRoute `/v1/chat/completions`.
- Модель `auto` по умолчанию: выбор маршрута и fallback выполняет OmniRoute.
- Персональная история сообщений в SQLite с ограниченным контекстом.
- Выбор модели пользователем через `/models` и `/model_set`.
- Команды `/start`, `/help`, `/new`, `/forget`, `/model`, `/models`, `/model_set`; владелец может вызвать `/stats`.
- Защита конфигурации: секреты задаются переменными окружения и не хранятся в Git.

Это первый рабочий фундамент, а не заявление о готовности всех будущих функций. Обработка изображений, документов и голосовых сообщений, долговременные факты памяти, веб-поиск и генерация изображений добавляются отдельными проверяемыми этапами.

## Требования

- Python 3.12+
- Telegram Bot Token существующего бота из @BotFather
- Доступный OmniRoute endpoint и API key
- Хотя бы один подключённый в OmniRoute провайдер с разрешённой моделью

## Настройка

1. Скопируй `.env.example` в `.env`.
2. Укажи `BOT_TOKEN` существующего бота `@AminaSuperAi`.
3. Укажи `OMNIROUTE_BASE_URL` — адрес OmniRoute с завершающим `/v1`.
4. Укажи `OMNIROUTE_API_KEY` — ключ из раздела API Keys в панели OmniRoute.
5. При необходимости укажи свой Telegram numeric ID в `ADMIN_IDS`.
6. Запусти:

```bash
pip install -r requirements.txt
python -m app
```

По умолчанию модель — `auto`. OmniRoute использует доступные подключения и собственную логику маршрутизации. Для выбора конкретной модели используй `/models`, затем `/model_set provider/model`.

## Запуск в Docker

```bash
docker build -t amina-ai .
docker run -d --name amina-ai --restart unless-stopped \
  --env-file .env \
  -v amina-data:/app/data \
  amina-ai
```

Том `/app/data` обязателен для сохранения SQLite между перезапусками. Не запускай несколько polling-копий одного Telegram-бота одновременно: Telegram вернёт конфликт getUpdates.

## OmniRoute

OmniRoute — отдельный AI gateway, а не библиотека, встроенная в этот репозиторий. Для локального экземпляра стандартный API root обычно `http://localhost:20128/v1`; для удалённого экземпляра используй его защищённый HTTPS URL. В панели OmniRoute создай API key и подключи провайдеры. Провайдеры могут требовать собственные аккаунты, ключи, подтверждение или платёжные данные.

`auto` не означает гарантированный безлимитный бесплатный ИИ. Бесплатные квоты, доступность моделей и условия задают сторонние провайдеры и они могут меняться. Не публикуй OmniRoute API key и не открывай панель/endpoint без защиты.

Документация: https://github.com/cheaper-inference/OmniRoute

## Хранение данных и приватность

История хранится в локальном файле SQLite `data/amina.sqlite3`. Текст текущего контекста отправляется выбранному AI-провайдеру через OmniRoute для генерации ответа. Не отправляй боту пароли, платёжные данные и другую секретную информацию. Для удаления истории используй `/forget`.

## Проверки

```bash
python -m unittest discover -s tests -v
python -m compileall -q app tests
```
