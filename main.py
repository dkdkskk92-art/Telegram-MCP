import asyncio
import html
import logging
import os
import random
from datetime import datetime, timedelta

from aiogram import Bot, Dispatcher, F
from aiogram.filters import Command, CommandStart
from aiogram.types import (
    CallbackQuery, InlineKeyboardButton, InlineKeyboardMarkup,
    LabeledPrice, Message, PreCheckoutQuery,
)

from database import (
    ensure_user, get_lcase_status, process_star_payment,
)

logging.basicConfig(
    level=os.getenv("LOG_LEVEL", "INFO"),
    format="%(asctime)s [%(levelname)s] %(message)s",
)
log = logging.getLogger("amina-payments")

TOKEN = os.getenv("PAYMENTS_BOT_TOKEN", "").strip()
if not TOKEN:
    raise RuntimeError("Не задан PAYMENTS_BOT_TOKEN — токен отдельного бота Amina | payments.")

LOG_CHAT_ID = os.getenv("PAYMENTS_LOG_CHAT_ID", "").strip()
SUPPORT_URL = os.getenv("PAYMENTS_SUPPORT_URL", "https://t.me/AntonVodka")

bot = Bot(TOKEN)
dp = Dispatcher()

# Пакеты соответствуют текущему магазину основного бота.
BUY_PACKAGES = [
    (1_000, 1, 0),
    (5_000, 5, 0),
    (10_000, 10, 0),
    (52_500, 50, 5),
    (110_000, 100, 10),
    (230_000, 200, 15),
    (600_000, 500, 20),
    (1_000_000, 1000, 0),
]
VIP_STARS = 10
VIP_DAYS = 7
LCASE_STARS = 25
LCASE_VIP_CHANCE = 15.0


def short_num(value: int) -> str:
    if value >= 1_000_000:
        return f"{value / 1_000_000:g} млн"
    if value >= 1_000:
        return f"{value / 1_000:g}к"
    return str(value)


def main_menu() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="💰 Купить msg", callback_data="menu_msg")],
        [
            InlineKeyboardButton(text="👑 Купить VIP", callback_data="buy_vip"),
            InlineKeyboardButton(text="🎁 Легендарный кейс", callback_data="buy_lcase"),
        ],
        [InlineKeyboardButton(text="💬 Поддержка", url=SUPPORT_URL)],
    ])


def msg_menu() -> InlineKeyboardMarkup:
    rows = []
    for amount, stars, bonus in BUY_PACKAGES:
        label = f"{short_num(amount)} msg — {stars} ⭐"
        if bonus:
            label += f" (+{bonus}%)"
        rows.append([InlineKeyboardButton(text=label, callback_data=f"msg_{stars}")])
    rows.append([InlineKeyboardButton(text="◀️ Назад", callback_data="menu_home")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def send_log(text: str) -> None:
    if not LOG_CHAT_ID:
        return
    try:
        await bot.send_message(int(LOG_CHAT_ID), text, parse_mode="HTML")
    except Exception:
        log.exception("Не удалось отправить лог платежа")


async def issue_invoice(
    chat_id: int,
    user_id: int,
    action: str,
    value: int,
    stars: int,
    title: str,
    description: str,
) -> None:
    await bot.send_invoice(
        chat_id=chat_id,
        title=title[:32],
        description=description[:255],
        payload=f"{action}|{user_id}|{value}",
        provider_token="",
        currency="XTR",
        prices=[LabeledPrice(label=title[:32], amount=stars)],
    )


@dp.message(CommandStart())
async def start(message: Message):
    if not await asyncio.to_thread(ensure_user, message.from_user):
        await message.answer("Сначала запусти основного бота: https://t.me/AminaGame")
        return

    # Deep link из Mini App и основного бота: t.me/AminaPaymentsGame?start=AminaPayments
    start_payload = (message.text or "").partition(" ")[2].strip()
    if start_payload == "AminaPayments":
        log.info("Пользователь %s перешёл из Амина | Sky Diamond по deep link AminaPayments",
                 message.from_user.id)
        greeting = (
            "✨ <b>Ты перешёл из «Амина | Sky Diamond»!</b>\n\n"
            "Теперь все покупки за Telegram Stars находятся здесь. "
            "Выбери, что хочешь приобрести — награда поступит на твой аккаунт "
            "в общей базе данных основного бота."
        )
    else:
        greeting = (
            "✨ <b>Амина | payments</b>\n\n"
            "Здесь можно безопасно купить Telegram Stars-покупки для "
            "«Амина | Sky Diamond». Все награды поступают на твой аккаунт "
            "в общей базе данных."
        )

    await message.answer(
        greeting + "\n\nВыбери покупку:",
        parse_mode="HTML",
        reply_markup=main_menu(),
    )


@dp.message(Command("buymsg"))
async def buymsg_command(message: Message):
    if not await asyncio.to_thread(ensure_user, message.from_user):
        await message.answer("Сначала запусти основного бота: https://t.me/AminaGame")
        return
    await message.answer("⭐ <b>Выбери пакет msg:</b>", parse_mode="HTML", reply_markup=msg_menu())


@dp.message(Command("buyvip"))
async def buyvip_command(message: Message):
    if not await asyncio.to_thread(ensure_user, message.from_user):
        await message.answer("Сначала запусти основного бота: https://t.me/AminaGame")
        return
    await issue_invoice(
        message.chat.id, message.from_user.id, "vip", VIP_DAYS, VIP_STARS,
        "VIP на 7 дней", "Активация VIP на 7 дней в Амина | Sky Diamond",
    )


@dp.message(Command("buycase"))
async def buycase_command(message: Message):
    if not await asyncio.to_thread(ensure_user, message.from_user):
        await message.answer("Сначала запусти основного бота: https://t.me/AminaGame")
        return
    status = await asyncio.to_thread(get_lcase_status, message.from_user.id)
    if not status["available"]:
        await message.answer(f"⏳ Легендарный кейс будет доступен через {status['remaining']}.")
        return
    await issue_invoice(
        message.chat.id, message.from_user.id, "lcase", LCASE_STARS, LCASE_STARS,
        "Легендарный кейс", "Открытие легендарного кейса за 25 Telegram Stars",
    )


@dp.callback_query(F.data == "menu_home")
async def menu_home(callback: CallbackQuery):
    await callback.message.edit_text(
        "✨ <b>Амина | payments</b>\n\nВыбери покупку:",
        parse_mode="HTML", reply_markup=main_menu(),
    )
    await callback.answer()


@dp.callback_query(F.data == "menu_msg")
async def menu_msg(callback: CallbackQuery):
    await callback.message.edit_text("⭐ <b>Выбери пакет msg:</b>", parse_mode="HTML", reply_markup=msg_menu())
    await callback.answer()


@dp.callback_query(F.data.startswith("msg_"))
async def buy_msg_callback(callback: CallbackQuery):
    try:
        stars = int(callback.data.split("_", 1)[1])
    except (ValueError, IndexError):
        await callback.answer("Некорректный пакет.", show_alert=True)
        return
    package = next((item for item in BUY_PACKAGES if item[1] == stars), None)
    if package is None:
        await callback.answer("Такого пакета нет.", show_alert=True)
        return
    amount, _, bonus = package
    if not await asyncio.to_thread(ensure_user, callback.from_user):
        await callback.answer("Сначала запусти основного бота @AminaGame.", show_alert=True)
        return
    try:
        await issue_invoice(
            callback.message.chat.id, callback.from_user.id, "msg", stars, stars,
            f"{short_num(amount)} msg", f"Покупка {amount:,} msg за {stars} Telegram Stars",
        )
    except Exception:
        log.exception("Не удалось создать счёт msg")
        await callback.answer("Не удалось создать счёт. Попробуй позже.", show_alert=True)
        return
    await callback.answer()


@dp.callback_query(F.data == "buy_vip")
async def buy_vip_callback(callback: CallbackQuery):
    if not await asyncio.to_thread(ensure_user, callback.from_user):
        await callback.answer("Сначала запусти основного бота @AminaGame.", show_alert=True)
        return
    try:
        await issue_invoice(
            callback.message.chat.id, callback.from_user.id, "vip", VIP_DAYS, VIP_STARS,
            "VIP на 7 дней", "Активация VIP на 7 дней в Амина | Sky Diamond",
        )
    except Exception:
        log.exception("Не удалось создать счёт VIP")
        await callback.answer("Не удалось создать счёт. Попробуй позже.", show_alert=True)
        return
    await callback.answer()


@dp.callback_query(F.data == "buy_lcase")
async def buy_lcase_callback(callback: CallbackQuery):
    if not await asyncio.to_thread(ensure_user, callback.from_user):
        await callback.answer("Сначала запусти основного бота @AminaGame.", show_alert=True)
        return
    status = await asyncio.to_thread(get_lcase_status, callback.from_user.id)
    if not status["available"]:
        await callback.answer(f"Кейс будет доступен через {status['remaining']}.", show_alert=True)
        return
    try:
        await issue_invoice(
            callback.message.chat.id, callback.from_user.id, "lcase", LCASE_STARS, LCASE_STARS,
            "Легендарный кейс", "Открытие легендарного кейса за 25 Telegram Stars",
        )
    except Exception:
        log.exception("Не удалось создать счёт кейса")
        await callback.answer("Не удалось создать счёт. Попробуй позже.", show_alert=True)
        return
    await callback.answer()


@dp.pre_checkout_query()
async def pre_checkout(query: PreCheckoutQuery):
    try:
        parts = (query.invoice_payload or "").split("|")
        if len(parts) != 3 or query.currency != "XTR":
            raise ValueError("invalid payload or currency")
        action, raw_user_id, raw_value = parts
        user_id, value = int(raw_user_id), int(raw_value)
        if user_id != query.from_user.id:
            raise ValueError("invoice owner mismatch")
        if action == "msg":
            package = next((p for p in BUY_PACKAGES if p[1] == value), None)
            if package is None or query.total_amount != value:
                raise ValueError("invalid msg package or price")
        elif action == "vip":
            if value != VIP_DAYS or query.total_amount != VIP_STARS:
                raise ValueError("invalid VIP invoice")
        elif action == "lcase":
            if value != LCASE_STARS or query.total_amount != LCASE_STARS:
                raise ValueError("invalid case invoice")
            status = await asyncio.to_thread(get_lcase_status, user_id)
            if not status["available"]:
                raise ValueError("case cooldown active")
        else:
            raise ValueError("unsupported purchase")
        await query.answer(ok=True)
    except Exception:
        log.exception("Pre-checkout отклонён")
        await query.answer(ok=False, error_message="Счёт недействителен или устарел. Создай новый счёт.")


def roll_legendary_case() -> tuple[str, int]:
    if random.random() * 100 < LCASE_VIP_CHANCE:
        return "case_vip", 30
    tiers = [(24_000, 25_000, 51.0), (25_000, 27_500, 25.5), (27_500, 31_000, 8.5)]
    roll = random.random() * sum(t[2] for t in tiers)
    for low, high, chance in tiers:
        if roll < chance:
            return "case_msg", random.randint(low, high)
        roll -= chance
    return "case_msg", 24_000


@dp.message(F.successful_payment)
async def successful_payment(message: Message):
    payment = message.successful_payment
    user = message.from_user
    try:
        parts = (payment.invoice_payload or "").split("|")
        if len(parts) != 3 or payment.currency != "XTR":
            raise ValueError("invalid payment payload")
        action, raw_user_id, raw_value = parts
        owner_id, value = int(raw_user_id), int(raw_value)
        if owner_id != user.id:
            raise ValueError("payment owner mismatch")

        if action == "msg":
            package = next((p for p in BUY_PACKAGES if p[1] == value), None)
            if package is None or payment.total_amount != value:
                raise ValueError("invalid paid msg package")
            reward_type, reward_value = "msg", package[0]
            reward_text = f"+{package[0]:,} msg"
        elif action == "vip":
            if value != VIP_DAYS or payment.total_amount != VIP_STARS:
                raise ValueError("invalid paid VIP")
            reward_type, reward_value = "vip", VIP_DAYS
            reward_text = f"VIP на {VIP_DAYS} дней"
        elif action == "lcase":
            if value != LCASE_STARS or payment.total_amount != LCASE_STARS:
                raise ValueError("invalid paid case")
            reward_type, reward_value = roll_legendary_case()
            reward_text = f"VIP на {reward_value} дней" if reward_type == "case_vip" else f"+{reward_value:,} msg"
        else:
            raise ValueError("unknown payment action")
    except Exception:
        log.exception("Не удалось проверить подтверждённый платёж")
        await message.answer(f"Платёж получен, но не прошёл проверку. Напиши в поддержку: {html.escape(SUPPORT_URL)}")
        return

    if not await asyncio.to_thread(ensure_user, user):
        await message.answer("Сначала запусти основного бота @AminaGame, чтобы связать аккаунт.")
        return
    result = await asyncio.to_thread(
        process_star_payment,
        user.id,
        payment.total_amount,
        payment.telegram_payment_charge_id,
        payment.provider_payment_charge_id or "",
        reward_type,
        reward_value,
    )
    if result.get("duplicate"):
        await message.answer("Этот платёж уже обработан. Повторная выдача не выполнялась.")
        return
    if not result.get("ok"):
        log.error("Не удалось выдать покупку: %s", result.get("error"))
        await message.answer("Оплата подтверждена Telegram, но выдача не завершилась автоматически. Напиши в поддержку.")
        await send_log(
            f"⚠️ <b>Ошибка выдачи покупки</b>\nПользователь: <code>{user.id}</code>\n"
            f"Stars: {payment.total_amount}\nCharge: <code>{html.escape(payment.telegram_payment_charge_id)}</code>"
        )
        return

    await message.answer(
        f"✅ <b>Оплата прошла успешно!</b>\n\n"
        f"└─ Оплачено: <b>{payment.total_amount} ⭐</b>\n"
        f"└─ Получено: <b>{reward_text}</b>\n"
        f"└─ Код платежа: <code>{result.get('payment_code') or '—'}</code>\n\n"
        f"Спасибо за покупку!",
        parse_mode="HTML",
    )
    await send_log(
        f"💳 <b>Amina | payments</b>\n"
        f"└─ Пользователь: <a href=\"tg://user?id={user.id}\">{html.escape(user.full_name)}</a> "
        f"(<code>{user.id}</code>)\n"
        f"└─ Покупка: <b>{html.escape(reward_text)}</b>\n"
        f"└─ Оплата: <b>{payment.total_amount} ⭐</b>\n"
        f"└─ Charge: <code>{html.escape(payment.telegram_payment_charge_id)}</code>"
    )


@dp.message(Command("paysupport"))
async def paysupport(message: Message):
    await message.answer(
        f"💬 <b>Поддержка платежей</b>\n\n"
        f"Если оплата прошла, но покупка не поступила, напиши: {html.escape(SUPPORT_URL)}\n"
        "Приложи сумму, дату и Telegram ID платежа из чека.",
        parse_mode="HTML",
    )


async def main():
    log.info("Amina | payments запускается")
    await bot.delete_webhook(drop_pending_updates=False)
    try:
        await dp.start_polling(bot)
    finally:
        await bot.session.close()


if __name__ == "__main__":
    asyncio.run(main())
