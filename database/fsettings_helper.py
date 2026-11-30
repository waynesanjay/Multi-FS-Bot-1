# database/fsettings_helper.py
# Global settings helpers — used by /fsettings (owner-only).
# Every function here writes to ALL bots' collections at once.
# Uses the RUNNING bots' db objects (registry) so their caches stay in sync.

from config import BOTS, DB_URI, DB_NAME
from database.database import get_db
from database.db_premium import PremiumDB


def _bot_ids():
    return [c["bot_id"] for c in BOTS if c.get("token")]


# ═══════════════════════════════════════════════════════════════════
#  ADMINS
# ═══════════════════════════════════════════════════════════════════
async def global_add_admin(user_id: int):
    for bid in _bot_ids():
        await get_db(bid).add_admin(user_id)


async def global_del_admin(user_id: int):
    for bid in _bot_ids():
        await get_db(bid).del_admin(user_id)


async def global_list_admins() -> list:
    seen = set()
    for bid in _bot_ids():
        for uid in await get_db(bid).get_all_admins():
            seen.add(uid)
    return sorted(seen)


# ═══════════════════════════════════════════════════════════════════
#  BANS
# ═══════════════════════════════════════════════════════════════════
async def global_add_ban(user_id: int):
    for bid in _bot_ids():
        await get_db(bid).add_ban_user(user_id)


async def global_del_ban(user_id: int):
    for bid in _bot_ids():
        await get_db(bid).del_ban_user(user_id)


async def global_list_bans() -> list:
    seen = set()
    for bid in _bot_ids():
        for uid in await get_db(bid).get_ban_users():
            seen.add(uid)
    return sorted(seen)


# ═══════════════════════════════════════════════════════════════════
#  PREMIUM
# ═══════════════════════════════════════════════════════════════════
async def global_add_premium(user_id: int, time_value: int, time_unit: str):
    results = []
    for bid in _bot_ids():
        prem = PremiumDB(DB_URI, DB_NAME, bid)
        exp = await prem.add_premium(user_id, time_value, time_unit)
        results.append((bid, exp))
    return results


async def global_remove_premium(user_id: int):
    for bid in _bot_ids():
        await PremiumDB(DB_URI, DB_NAME, bid).remove_premium(user_id)


async def global_list_premium() -> list:
    seen = set()
    for bid in _bot_ids():
        users = await PremiumDB(DB_URI, DB_NAME, bid).list_premium_users()
        for line in users:
            try:
                seen.add(int(line.split()[1]))
            except Exception:
                pass
    return sorted(seen)
