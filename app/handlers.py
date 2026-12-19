import html
import logging

from aiogram import F, Router
from aiogram.filters import Command, CommandStart
from aiogram.types import Message

from app.config import settings
from app.database import Database
from app.services.ai_client import AIClient

router = Router()
log = logging.getLogger(__name__)


def split_text(text: str, limit: int) -> list[str]:
    parts: list[str] = []
    remaining = text.strip()
    while remaining:
        if len(remaining) <= limit:
            parts.append(remaining)
            break
        cut = remaining.rfind("\n", 0, limit)
        if cut < limit // 2:
            cut = remaining.rfind(" ", 0, limit)
        if cut < limit // 2:
            cut = limit
        parts.append(remaining[:cut].rstrip())
        remaining = remaining[cut:].lstrip()
    return parts or ["…"]


async def send_long(message: Message, text: str) -> None:
    # Model output is untrusted text; escape it because the bot uses HTML parse mode.
    for part in split_text(text, settings.max_reply_chars):
        await message.answer(html.escape(part))


async def register(message: Message, db: Database) -> None:
    user = message.from_user
    if user:
        await db.touch_user(user.id, user.username, user.first_name or "")


@router.message(CommandStart())
async def start(message: Message, db: Database) -> None:
    await register(message, db)
    await message.answer(
        "Привет! Я <b>Амина</b> — твой ИИ-помощник. 💙\n\n"
        "Напиши мне сообщение, и мы начнём общаться. "
        "Я сохраняю контекст диалога, чтобы учитывать предыдущие сообщения.\n\n"
        "Команды: /help"
    )


@router.message(Command("help"))
async def help_command(message: Message) -> None:
    await message.answer(
        "<b>Команды Амины</b>\n"
        "/start — начать работу\n"
        "/help — помощь\n"
        "/new — очистить текущую историю диалога\n"
        "/model — показать используемую модель\n"
        "/models — список моделей, доступных через OmniRoute\n"
        "/model_set — выбрать модель (укажи её название после команды)\n"
        "/forget — удалить историю переписки\n"
        "/stats — статистика (только владелец)\n\n"
        "Просто отправь текстовое сообщение, чтобы поговорить со мной."
    )


@router.message(Command("new"))
@router.message(Command("forget"))
async def clear_history(message: Message, db: Database) -> None:
    await register(message, db)
    await db.clear_history(message.from_user.id)
    await message.answer("История диалога очищена. Начнём с чистого листа. 💙")


@router.message(Command("model"))
async def current_model(message: Message, db: Database) -> None:
    await register(message, db)
    model = await db.get_model(message.from_user.id, settings.default_model)
    await message.answer(f"Сейчас используется модель: <code>{html.escape(model)}</code>.")


@router.message(Command("models"))
async def models(message: Message, ai: AIClient) -> None:
    try:
        available = await ai.list_models()
        if not available:
            await message.answer("OmniRoute пока не вернул список моделей.")
            return
        text = "Доступные модели\n" + "\n".join(
            f"• {name}" for name in available[:80]
        )
        if len(available) > 80:
            text += f"\n…и ещё {len(available) - 80}."
        text += "\n\nЧтобы выбрать модель, отправь: /model_set имя-модели"
        await send_long(message, text)
    except Exception:
        log.exception("Could not fetch model catalog")
        await message.answer("Не удалось получить модели. Проверь подключение OmniRoute и API-ключ.")


@router.message(Command("model_set"))
async def set_model(message: Message, db: Database, ai: AIClient) -> None:
    await register(message, db)
    model = (message.text or "").partition(" ")[2].strip()
    if not model:
        await message.answer("Укажи название модели: <code>/model_set auto</code> или <code>/model_set provider/model</code>")
        return
    if len(model) > 160 or any(ch.isspace() for ch in model):
        await message.answer("Название модели должно быть одной строкой без пробелов.")
        return
    try:
        available = await ai.list_models()
        if model != "auto" and model not in available:
            await message.answer("Такой модели нет в списке, доступном этому API-ключу. Используй /models.")
            return
    except Exception:
        await message.answer("Сейчас не могу проверить каталог моделей. Попробуй позже.")
        return
    await db.set_model(message.from_user.id, model)
    await message.answer(f"Модель изменена на <code>{html.escape(model)}</code>.")


@router.message(Command("stats"))
async def stats(message: Message, db: Database) -> None:
    if not message.from_user or message.from_user.id not in settings.admin_ids:
        return
    users, messages = await db.stats()
    await message.answer(f"<b>Статистика</b>\nПользователей: {users}\nСообщений: {messages}")


@router.message(F.text)
async def chat(message: Message, db: Database, ai: AIClient) -> None:
    if not message.from_user or not message.text:
        return
    if message.text.startswith("/"):
        return
    await register(message, db)
    user_id = message.from_user.id
    await db.add_message(user_id, "user", message.text)
    context = await db.get_context(user_id, settings.context_messages)
    status = await message.answer("Думаю… 💭")
    try:
        model = await db.get_model(user_id, settings.default_model)
        answer = await ai.reply(context, model)
        await db.add_message(user_id, "assistant", answer)
        await send_long(message, answer)
        await status.delete()
    except Exception:
        log.exception("AI request failed for user %s", user_id)
        try:
            await status.edit_text(
                "Не удалось получить ответ от ИИ. Проверь, что OmniRoute запущен, "
                "у него подключён хотя бы один провайдер и API-ключ действителен. "
                "Попробуй ещё раз немного позже."
            )
        except Exception:
            log.exception("Could not update the temporary status message")
