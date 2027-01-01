# Amina | payments

Отдельный Telegram-бот для приёма платежей Telegram Stars и выдачи покупок в общей PostgreSQL-базе проекта Amina.

## Покупки в первой версии

- msg: пакеты по действующей таблице основного бота;
- VIP: 7 дней за 10 ⭐;
- легендарный кейс: 25 ⭐, приз 24 000–31 000 msg или VIP на 30 дней.

Платежи принимаются официальными Telegram invoices в валюте `XTR`. Provider token не нужен.

## Переменные окружения

- `PAYMENTS_BOT_TOKEN` — токен нового бота от BotFather;
- `AminaDatabase` — та же PostgreSQL URL, что подключена к основному боту;
- `PAYMENTS_LOG_CHAT_ID` — необязательный чат для логов;
- `PAYMENTS_SUPPORT_URL` — ссылка поддержки.

## Запуск

```bash
pip install -r requirements.txt
python main.py
```

Docker entrypoint: `python main.py`.

## Важно

Бот использует существующие таблицы `users`, `payments`, `transactions`, `marriages` и `case_cooldowns`. Награды зачисляются в тот же аккаунт, который используется ботом «Амина | Sky Diamond». Уникальный Telegram charge ID предотвращает повторную выдачу одного платежа.
