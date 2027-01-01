import os
import threading
from datetime import datetime, timedelta

import psycopg
from psycopg_pool import ConnectionPool

DATABASE_URL = os.getenv("AminaDatabase", "").strip()
if not DATABASE_URL:
    raise RuntimeError("Не задана переменная AminaDatabase — нужна общая PostgreSQL-база Amina.")

_pool = None
_pool_lock = threading.Lock()


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        with _pool_lock:
            if _pool is None:
                _pool = ConnectionPool(
                    conninfo=DATABASE_URL,
                    min_size=1,
                    max_size=5,
                    timeout=10,
                    kwargs={"connect_timeout": 10},
                    open=True,
                )
    return _pool


def ensure_user(user) -> None:
    """Обновляет профиль в общей таблице users или создаёт минимальную запись."""
    now = datetime.now().isoformat()
    with pool().connection() as conn:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO users (user_id, username, full_name, msg_count, last_activity)
                VALUES (%s, %s, %s, 0, %s)
                ON CONFLICT (user_id) DO UPDATE SET
                    username = EXCLUDED.username,
                    full_name = EXCLUDED.full_name,
                    last_activity = EXCLUDED.last_activity
                """,
                (user.id, user.username, user.full_name, now),
            )


def _vip_active(cur, user_id: int, now: datetime | None = None) -> bool:
    cur.execute("SELECT vip_until FROM users WHERE user_id = %s", (user_id,))
    row = cur.fetchone()
    if not row or not row[0]:
        return False
    try:
        until = datetime.fromisoformat(row[0])
    except (TypeError, ValueError):
        return False
    return until > (now or datetime.now())


def get_lcase_status(user_id: int) -> dict:
    now = datetime.now()
    with pool().connection() as conn:
        with conn.cursor() as cur:
            if _vip_active(cur, user_id, now):
                return {"available": True, "remaining": "0 мин."}
            cur.execute(
                "SELECT last_open FROM case_cooldowns WHERE user_id = %s AND case_type = %s",
                (user_id, "lcase"),
            )
            row = cur.fetchone()
    if not row or not row[0]:
        return {"available": True, "remaining": "0 мин."}
    try:
        last_open = datetime.fromisoformat(row[0])
    except (TypeError, ValueError):
        return {"available": True, "remaining": "0 мин."}
    seconds = 3600 - int((now - last_open).total_seconds())
    if seconds <= 0:
        return {"available": True, "remaining": "0 мин."}
    hours, remainder = divmod(seconds, 3600)
    minutes = (remainder + 59) // 60
    return {
        "available": False,
        "remaining": f"{hours} ч. {minutes} мин." if hours else f"{minutes} мин.",
    }


def process_star_payment(
    user_id: int,
    stars: int,
    telegram_charge_id: str,
    provider_charge_id: str,
    reward_type: str,
    reward_value: int,
) -> dict:
    """Charge ID, награда и кулдаун кейса фиксируются одной транзакцией."""
    if not telegram_charge_id or stars <= 0:
        return {"ok": False, "error": "invalid_payment"}
    if reward_type not in {"msg", "vip", "case_msg", "case_vip"}:
        return {"ok": False, "error": "invalid_reward"}

    now = datetime.now()
    now_text = now.isoformat()
    with pool().connection() as conn:
        try:
            with conn.transaction():
                with conn.cursor() as cur:
                    cur.execute(
                        """
                        INSERT INTO payments
                            (user_id, stars_amount, msg_amount, telegram_charge_id,
                             provider_charge_id, created_at)
                        VALUES (%s, %s, 0, %s, %s, %s)
                        RETURNING id
                        """,
                        (user_id, stars, telegram_charge_id, provider_charge_id or "", now_text),
                    )
                    payment_id = cur.fetchone()[0]
                    result = {"ok": True, "duplicate": False, "balance": None, "vip_until": None, "payment_code": None}

                    if reward_type in {"msg", "case_msg"}:
                        amount = int(reward_value)
                        if amount <= 0:
                            raise ValueError("invalid_msg_reward")
                        cur.execute(
                            "SELECT id FROM marriages WHERE user1_id = %s OR user2_id = %s LIMIT 1",
                            (user_id, user_id),
                        )
                        marriage = cur.fetchone()
                        if marriage:
                            cur.execute(
                                "UPDATE marriages SET balance = balance + %s WHERE id = %s",
                                (amount, marriage[0]),
                            )
                            cur.execute("SELECT balance FROM marriages WHERE id = %s", (marriage[0],))
                            result["balance"] = cur.fetchone()[0]
                        else:
                            cur.execute(
                                "UPDATE users SET msg_count = COALESCE(msg_count, 0) + %s WHERE user_id = %s",
                                (amount, user_id),
                            )
                            if cur.rowcount != 1:
                                raise RuntimeError("user_not_found")
                            cur.execute("SELECT msg_count FROM users WHERE user_id = %s", (user_id,))
                            result["balance"] = cur.fetchone()[0]
                        cur.execute("UPDATE payments SET msg_amount = %s WHERE id = %s", (amount, payment_id))
                        kind = "stars_buy" if reward_type == "msg" else "lcase_stars_prize"
                        cur.execute(
                            """
                            INSERT INTO transactions (from_id, to_id, amount, kind, created_at)
                            VALUES (%s, %s, %s, %s, %s)
                            """,
                            (user_id, user_id, amount, kind, now_text),
                        )
                        if reward_type == "msg":
                            result["payment_code"] = f"#paymsg{payment_id}"
                            cur.execute(
                                "UPDATE payments SET payment_code = %s WHERE id = %s",
                                (result["payment_code"], payment_id),
                            )

                    elif reward_type in {"vip", "case_vip"}:
                        days = int(reward_value)
                        if days <= 0 or days > 365:
                            raise ValueError("invalid_vip_days")
                        cur.execute("SELECT vip_until FROM users WHERE user_id = %s FOR UPDATE", (user_id,))
                        row = cur.fetchone()
                        if not row:
                            raise RuntimeError("user_not_found")
                        try:
                            base = datetime.fromisoformat(row[0]) if row[0] else now
                            if base < now:
                                base = now
                        except (TypeError, ValueError):
                            base = now
                        new_until = (base + timedelta(days=days)).isoformat()
                        cur.execute("UPDATE users SET vip_until = %s WHERE user_id = %s", (new_until, user_id))
                        result["vip_until"] = new_until
                        kind = "stars_buy_vip" if reward_type == "vip" else "lcase_stars_vip_prize"
                        cur.execute(
                            """
                            INSERT INTO transactions (from_id, to_id, amount, kind, created_at)
                            VALUES (%s, %s, 0, %s, %s)
                            """,
                            (user_id, user_id, kind, now_text),
                        )

                    if reward_type in {"case_msg", "case_vip"}:
                        cur.execute(
                            """
                            INSERT INTO case_cooldowns (user_id, case_type, last_open)
                            VALUES (%s, %s, %s)
                            ON CONFLICT (user_id, case_type)
                            DO UPDATE SET last_open = EXCLUDED.last_open
                            """,
                            (user_id, "lcase", now_text),
                        )
                    return result
        except psycopg.errors.UniqueViolation:
            return {"ok": False, "duplicate": True, "error": "duplicate_charge"}
        except Exception as exc:
            log_error = f"{type(exc).__name__}: {exc}"
            print(f"[DB] process_star_payment failed: {log_error}")
            return {"ok": False, "duplicate": False, "error": log_error}
