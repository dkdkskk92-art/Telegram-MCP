from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import uuid4

import psycopg
from psycopg.rows import dict_row


class Database:
    """Работа с общей PostgreSQL AminaGame."""

    def __init__(self, dsn: str):
        self.dsn = dsn

    def connect(self):
        return psycopg.connect(self.dsn, row_factory=dict_row, connect_timeout=15)

    def init(self) -> None:
        # Таблица заказов принадлежит платёжному сервису. Основные таблицы
        # users, payments, transactions создаются и обслуживаются AminaGame.
        with self.connect() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS payment_orders (
                    token TEXT PRIMARY KEY,
                    user_id BIGINT NOT NULL,
                    action TEXT NOT NULL,
                    item_value BIGINT NOT NULL,
                    stars_amount BIGINT NOT NULL,
                    reward_type TEXT NOT NULL,
                    reward_value BIGINT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'pending',
                    created_at TEXT NOT NULL,
                    expires_at TEXT NOT NULL,
                    telegram_charge_id TEXT UNIQUE,
                    paid_at TEXT
                )
            """)
            conn.execute("""
                CREATE INDEX IF NOT EXISTS idx_payment_orders_user_status
                ON payment_orders(user_id, status)
            """)

    def get_order(self, token: str):
        with self.connect() as conn:
            return conn.execute(
                "SELECT * FROM payment_orders WHERE token = %s",
                (token,),
            ).fetchone()

    def create_order(
        self, user_id: int, action: str, item_value: int, stars_amount: int,
        reward_type: str, reward_value: int, lifetime_minutes: int = 20,
    ) -> str:
        """Создаёт одноразовый заказ. Вызывается основным ботом AminaGame."""
        if user_id <= 0 or stars_amount <= 0 or reward_value < 0:
            raise ValueError("Некорректные параметры заказа.")
        token = uuid4().hex
        now = datetime.now(timezone.utc)
        with self.connect() as conn:
            conn.execute(
                """INSERT INTO payment_orders
                   (token, user_id, action, item_value, stars_amount,
                    reward_type, reward_value, status, created_at, expires_at)
                   VALUES (%s,%s,%s,%s,%s,%s,%s,'pending',%s,%s)""",
                (
                    token, user_id, action, item_value, stars_amount,
                    reward_type, reward_value, now.isoformat(),
                    (now + timedelta(minutes=lifetime_minutes)).isoformat(),
                ),
            )
        return token

    def order_is_valid(self, token: str, user_id: int, stars_amount: int):
        with self.connect() as conn:
            return conn.execute(
                """SELECT token FROM payment_orders
                   WHERE token=%s AND user_id=%s AND stars_amount=%s
                     AND status='pending' AND expires_at > %s""",
                (token, user_id, stars_amount, datetime.now(timezone.utc).isoformat()),
            ).fetchone() is not None

    def complete_payment(
        self, token: str, user_id: int, stars: int, charge_id: str,
        provider_charge_id: str,
    ) -> dict[str, Any]:
        """Атомарно фиксирует charge_id, выдаёт товар и закрывает заказ."""
        if not charge_id or stars <= 0:
            return {"ok": False, "error": "invalid_payment"}

        with self.connect() as conn:
            with conn.transaction():
                order = conn.execute(
                    "SELECT * FROM payment_orders WHERE token=%s FOR UPDATE",
                    (token,),
                ).fetchone()
                if not order:
                    return {"ok": False, "error": "order_not_found"}
                if order["user_id"] != user_id or order["stars_amount"] != stars:
                    return {"ok": False, "error": "payment_mismatch"}
                if order["status"] == "paid":
                    return {"ok": False, "duplicate": True}
                if order["status"] != "pending":
                    return {"ok": False, "error": "order_not_pending"}

                payment = conn.execute(
                    """INSERT INTO payments
                       (user_id, stars_amount, msg_amount, telegram_charge_id,
                        provider_charge_id, created_at)
                       VALUES (%s,%s,0,%s,%s,%s)
                       ON CONFLICT (telegram_charge_id) DO NOTHING
                       RETURNING id""",
                    (
                        user_id, stars, charge_id, provider_charge_id or "",
                        datetime.now(timezone.utc).isoformat(),
                    ),
                ).fetchone()
                if not payment:
                    return {"ok": False, "duplicate": True}

                reward_type = order["reward_type"]
                reward_value = int(order["reward_value"])
                result: dict[str, Any] = {"ok": True, "payment_id": payment["id"]}

                if reward_type in ("msg", "lcase_msg"):
                    marriage = conn.execute(
                        "SELECT id FROM marriages WHERE user1_id=%s OR user2_id=%s LIMIT 1",
                        (user_id, user_id),
                    ).fetchone()
                    if marriage:
                        row = conn.execute(
                            "UPDATE marriages SET balance=balance+%s WHERE id=%s RETURNING balance",
                            (reward_value, marriage["id"]),
                        ).fetchone()
                    else:
                        row = conn.execute(
                            "UPDATE users SET msg_count=msg_count+%s WHERE user_id=%s RETURNING msg_count",
                            (reward_value, user_id),
                        ).fetchone()
                    if not row:
                        raise RuntimeError("user_not_found")
                    result["balance"] = int(row["balance"] if marriage else row["msg_count"])
                    conn.execute(
                        "UPDATE payments SET msg_amount=%s WHERE id=%s",
                        (reward_value, payment["id"]),
                    )
                    kind = "stars_buy" if reward_type == "msg" else "lcase_stars_prize"
                    conn.execute(
                        """INSERT INTO transactions(from_id,to_id,amount,kind,created_at)
                           VALUES(%s,%s,%s,%s,%s)""",
                        (user_id, user_id, reward_value, kind, datetime.now(timezone.utc).isoformat()),
                    )
                    if reward_type == "msg":
                        result["payment_code"] = f"#paymsg{payment['id']}"
                        conn.execute(
                            "UPDATE payments SET payment_code=%s WHERE id=%s",
                            (result["payment_code"], payment["id"]),
                        )
                elif reward_type in ("vip", "lcase_vip"):
                    if not 1 <= reward_value <= 365:
                        raise ValueError("invalid_vip_days")
                    user = conn.execute(
                        "SELECT vip_until FROM users WHERE user_id=%s FOR UPDATE",
                        (user_id,),
                    ).fetchone()
                    if not user:
                        raise RuntimeError("user_not_found")
                    now = datetime.now(timezone.utc).replace(tzinfo=None)
                    try:
                        base = datetime.fromisoformat(user["vip_until"]) if user["vip_until"] else now
                        if base < now:
                            base = now
                    except (TypeError, ValueError):
                        base = now
                    until = (base + timedelta(days=reward_value)).isoformat()
                    conn.execute("UPDATE users SET vip_until=%s WHERE user_id=%s", (until, user_id))
                    conn.execute(
                        """INSERT INTO transactions(from_id,to_id,amount,kind,created_at)
                           VALUES(%s,%s,0,%s,%s)""",
                        (
                            user_id, user_id,
                            "stars_buy_vip" if reward_type == "vip" else "lcase_stars_vip_prize",
                            datetime.now(timezone.utc).isoformat(),
                        ),
                    )
                    result["vip_until"] = until
                else:
                    raise ValueError(f"unsupported_reward_type:{reward_type}")

                if reward_type in ("lcase_msg", "lcase_vip"):
                    now_text = datetime.now(timezone.utc).isoformat()
                    conn.execute(
                        """INSERT INTO case_cooldowns(user_id,case_type,last_open)
                           VALUES(%s,'lcase',%s)
                           ON CONFLICT(user_id,case_type)
                           DO UPDATE SET last_open=EXCLUDED.last_open""",
                        (user_id, now_text),
                    )

                conn.execute(
                    """UPDATE payment_orders SET status='paid',
                       telegram_charge_id=%s, paid_at=%s WHERE token=%s""",
                    (charge_id, datetime.now(timezone.utc).isoformat(), token),
                )
                return result
