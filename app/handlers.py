from aiogram import F, Router
from aiogram.filters import CommandStart, Command
from aiogram.types import (
    Message, PreCheckoutQuery, LabeledPrice,
    InlineKeyboardMarkup, InlineKeyboardButton,
)
from aiogram.exceptions import TelegramBadRequest

from app.db import Database
from app.config import Settings

router = Router()


def register_handlers(db: Database, settings: Settings):
    @router.message(CommandStart())
    async def start(message: Message):
        parts = (message.text or "").split(maxsplit=1)
        token = parts[1].strip() if len(parts) == 2 else ""
        if not token:
            await message.answer(
                "⭐ <b>Амина | payments</b>\n\n"
                "Этот бот безопасно принимает оплату Telegram Stars. "
                "Чтобы оплатить покупку, откройте ссылку, которую вы получили в основном боте.",
                parse_mode="HTML",
                reply_markup=InlineKeyboardMarkup(inline_keyboard=[[
                    InlineKeyboardButton(text="Вернуться в Амина | игры", url=settings.main_bot_url)
                ]]),
            )
            return

        order = db.get_order(token)
        if not order or order["user_id"] != message.from_user.id:
            await message.answer("❌ Счёт не найден или ссылка предназначена другому пользователю.")
            return
        if order["status"] != "pending":
            await message.answer("Этот счёт уже использован или закрыт.")
            return

        try:
            await message.answer_invoice(
                title="Покупка в Амина | игры",
                description=f"Заказ {order['action']} · {order['stars_amount']} Telegram Stars",
                payload=token,
                provider_token="",
                currency="XTR",
                prices=[LabeledPrice(label="Покупка", amount=int(order["stars_amount"]))],
            )
        except TelegramBadRequest:
            await message.answer("Не удалось выставить счёт. Вернитесь в основной бот и создайте новый.")

    @router.pre_checkout_query()
    async def pre_checkout(query: PreCheckoutQuery):
        token = query.invoice_payload or ""
        valid = (
            query.currency == "XTR"
            and query.total_amount > 0
            and db.order_is_valid(token, query.from_user.id, query.total_amount)
        )
        if valid:
            await query.answer(ok=True)
        else:
            await query.answer(
                ok=False,
                error_message="Счёт недействителен или устарел. Создайте новый в основном боте.",
            )

    @router.message(F.successful_payment)
    async def successful_payment(message: Message):
        payment = message.successful_payment
        try:
            result = db.complete_payment(
                token=payment.invoice_payload or "",
                user_id=message.from_user.id,
                stars=payment.total_amount,
                charge_id=payment.telegram_payment_charge_id,
                provider_charge_id=payment.provider_payment_charge_id or "",
            )
        except Exception:
            # Не подтверждаем выдачу при ошибке БД: платёж уже совершен,
            # charge ID остаётся доступен в логах для безопасного ручного разбора.
            import logging
            logging.exception("Could not process confirmed Telegram Stars payment")
            await message.answer(
                "⚠️ Telegram подтвердил оплату, но выдача покупки задерживается. "
                f"Обратитесь в поддержку: {settings.support_url}"
            )
            return

        if result.get("duplicate"):
            await message.answer("⚠️ Этот платёж уже обработан. Повторная выдача не выполнялась.")
            return
        if not result.get("ok"):
            await message.answer(
                "⚠️ Не удалось сопоставить оплату с заказом. "
                f"Обратитесь в поддержку: {settings.support_url}"
            )
            return

        order = db.get_order(payment.invoice_payload or "")
        if order["reward_type"] in ("msg", "lcase_msg"):
            await message.answer(
                "✅ <b>Оплата получена!</b>\n"
                f"└ ⭐ Оплачено: <b>{payment.total_amount}</b>\n"
                f"└ 💰 Начислено: <b>+{order['reward_value']:,} msg</b>\n"
                f"└ Баланс: <b>{result.get('balance', 0):,} msg</b>",
                parse_mode="HTML",
            )
        elif order["reward_type"] in ("vip", "lcase_vip"):
            await message.answer(
                "👑 <b>VIP активирован!</b>\n"
                f"└ ⭐ Оплачено: <b>{payment.total_amount}</b>\n"
                f"└ Срок: <b>{order['reward_value']} дней</b>\n"
                f"└ До: <code>{result.get('vip_until', '')}</code>",
                parse_mode="HTML",
            )
        else:
            await message.answer("✅ Оплата получена и покупка обработана.")

    @router.message(Command("paysupport"))
    async def pay_support(message: Message):
        await message.answer(
            "💬 Поддержка по платежам\n"
            f"Если оплата прошла, но покупка не выдана: {settings.support_url}"
        )

    return router
