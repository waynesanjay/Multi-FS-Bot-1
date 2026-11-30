# database/database.py
import time
import logging

from database.mongo import get_client
from config import DB_URI, DB_NAME

logging.basicConfig(level=logging.INFO)

# ═══════════════════════════════════════════════════════════════════════
#  DEFAULTS
# ═══════════════════════════════════════════════════════════════════════
default_verify = {
    'is_verified': False,
    'verified_time': 0,
    'verify_token': "",
    'link': "",
}

DEFAULT_AUTO_DELETE_TIMER = 300
DEFAULT_FS_EXPIRY_TIMER   = 600

# Settings/admins/fsub docs are cached in memory for this many seconds.
# Every write through this class clears the cache immediately.
CACHE_TTL = 30

_REGISTRY = {}   # bot_id -> SS_BOTZ  (so /fsettings writes hit the live cache)


def get_db(bot_id: str):
    db = _REGISTRY.get(bot_id)
    if db is None:
        db = SS_BOTZ(DB_URI, DB_NAME, bot_id)
    return db


def new_user(id):
    return {
        '_id': id,
        'verify_status': {
            'is_verified': False,
            'verified_time': "",
            'verify_token': "",
            'link': "",
        },
    }


# ═══════════════════════════════════════════════════════════════════════
#  MAIN DB CLASS  (per-bot — pass bot_id at construction)
# ═══════════════════════════════════════════════════════════════════════
class SS_BOTZ:

    def __init__(self, DB_URI, DB_NAME, bot_id: str):
        self.dbclient = get_client()            # shared client
        self.database = self.dbclient[DB_NAME]
        self.bot_id = bot_id

        self.user_data              = self.database[f'users_{bot_id}']
        self.count_data             = self.database[f'count_{bot_id}']
        self.banned_user_data       = self.database[f'banned_user_{bot_id}']
        self.rqst_fsub_Channel_data = self.database[f'request_fsub_{bot_id}']
        self.bot_stgs               = self.database[f'bot_settings_{bot_id}']
        self.autodel                = self.database[f'autodel_{bot_id}']

        self._cache = {}
        _REGISTRY[bot_id] = self

    async def ensure_indexes(self):
        try:
            await self.autodel.create_index("due")
        except Exception as e:
            logging.warning(f"[{self.bot_id}] index error: {e}")

    # ═════════════════════════════════════════════════════════════════
    #  CACHE + INTERNAL HELPERS
    # ═════════════════════════════════════════════════════════════════
    async def _cached(self, doc_id: str):
        now = time.monotonic()
        hit = self._cache.get(doc_id)
        if hit and now - hit[0] < CACHE_TTL:
            return hit[1]
        doc = await self.bot_stgs.find_one({"_id": doc_id})
        self._cache[doc_id] = (now, doc)
        return doc

    def _invalidate(self):
        self._cache.clear()

    async def _get_settings(self) -> dict:
        return await self._cached("bot_settings") or {}

    async def _set_settings(self, patch: dict):
        await self.bot_stgs.update_one(
            {"_id": "bot_settings"}, {"$set": patch}, upsert=True,
        )
        self._invalidate()

    # ═════════════════════════════════════════════════════════════════
    #  USER DATA
    # ═════════════════════════════════════════════════════════════════
    async def present_user(self, user_id: int):
        return bool(await self.user_data.find_one({'_id': user_id}, {'_id': 1}))

    async def add_user(self, user_id: int):
        await self.user_data.insert_one({'_id': user_id})

    async def full_userbase(self):
        docs = await self.user_data.find({}, {'_id': 1}).to_list(length=None)
        return [d['_id'] for d in docs]

    async def del_user(self, user_id: int):
        await self.user_data.delete_one({'_id': user_id})

    # ═════════════════════════════════════════════════════════════════
    #  VERIFY COUNT
    # ═════════════════════════════════════════════════════════════════
    async def set_verify_count(self, user_id: int, count: int):
        await self.count_data.update_one(
            {'_id': user_id}, {'$set': {'verify_count': count}}, upsert=True
        )

    async def get_verify_count(self, user_id: int):
        u = await self.count_data.find_one({'_id': user_id})
        return u.get('verify_count', 0) if u else 0

    async def reset_all_verify_counts(self):
        await self.count_data.update_many({}, {'$set': {'verify_count': 0}})

    async def get_total_verify_count(self):
        pipeline = [{"$group": {"_id": None, "total": {"$sum": "$verify_count"}}}]
        r = await self.count_data.aggregate(pipeline).to_list(length=1)
        return r[0]["total"] if r else 0

    # ═════════════════════════════════════════════════════════════════
    #  ADMINS
    # ═════════════════════════════════════════════════════════════════
    async def get_all_admins(self):
        doc = await self._cached("admins")
        return list(doc.get("ids", [])) if doc else []

    async def admin_exist(self, admin_id: int):
        return admin_id in await self.get_all_admins()

    async def add_admin(self, admin_id: int):
        await self.bot_stgs.update_one(
            {"_id": "admins"}, {"$addToSet": {"ids": int(admin_id)}}, upsert=True,
        )
        self._invalidate()

    async def del_admin(self, admin_id: int):
        await self.bot_stgs.update_one(
            {"_id": "admins"}, {"$pull": {"ids": int(admin_id)}},
        )
        self._invalidate()

    # ═════════════════════════════════════════════════════════════════
    #  BANNED USERS
    # ═════════════════════════════════════════════════════════════════
    async def ban_user_exist(self, user_id: int):
        return bool(await self.banned_user_data.find_one({'_id': user_id}, {'_id': 1}))

    async def add_ban_user(self, user_id: int):
        if not await self.ban_user_exist(user_id):
            await self.banned_user_data.insert_one({'_id': user_id})

    async def del_ban_user(self, user_id: int):
        if await self.ban_user_exist(user_id):
            await self.banned_user_data.delete_one({'_id': user_id})

    async def get_ban_users(self):
        docs = await self.banned_user_data.find({}, {'_id': 1}).to_list(length=None)
        return [d['_id'] for d in docs]

    # ═════════════════════════════════════════════════════════════════
    #  FORCE-SUB CHANNELS
    # ═════════════════════════════════════════════════════════════════
    async def show_channels(self):
        doc = await self._cached("fsub")
        return [c["_id"] for c in doc.get("channels", [])] if doc else []

    async def channel_exist(self, channel_id: int):
        return int(channel_id) in await self.show_channels()

    async def add_channel(self, channel_id: int):
        channel_id = int(channel_id)
        if await self.channel_exist(channel_id):
            return
        await self.bot_stgs.update_one(
            {"_id": "fsub"},
            {"$addToSet": {"channels": {"_id": channel_id, "mode": "off"}}},
            upsert=True,
        )
        self._invalidate()

    async def rem_channel(self, channel_id: int):
        await self.bot_stgs.update_one(
            {"_id": "fsub"},
            {"$pull": {"channels": {"_id": int(channel_id)}}},
        )
        self._invalidate()

    async def get_channel_mode(self, channel_id: int):
        doc = await self._cached("fsub")
        if not doc:
            return "off"
        for c in doc.get("channels", []):
            if c.get("_id") == int(channel_id):
                return c.get("mode", "off")
        return "off"

    async def set_channel_mode(self, channel_id: int, mode: str):
        await self.bot_stgs.update_one(
            {"_id": "fsub", "channels._id": int(channel_id)},
            {"$set": {"channels.$[el].mode": mode}},
            array_filters=[{"el._id": int(channel_id)}],
        )
        self._invalidate()

    async def get_fsub_stats(self):
        doc = await self._cached("fsub")
        if not doc:
            return {"total": 0, "enabled": 0, "disabled": 0}
        channels = doc.get("channels", [])
        enabled = sum(1 for c in channels if c.get("mode") == "on")
        return {
            "total": len(channels),
            "enabled": enabled,
            "disabled": len(channels) - enabled,
        }

    # request sub
    async def req_user(self, channel_id: int, user_id: int):
        try:
            await self.rqst_fsub_Channel_data.update_one(
                {'_id': int(channel_id)},
                {'$addToSet': {'user_ids': int(user_id)}},
                upsert=True,
            )
        except Exception as e:
            print(f"[DB ERROR] req_user: {e}")

    async def del_req_user(self, channel_id: int, user_id: int):
        await self.rqst_fsub_Channel_data.update_one(
            {'_id': int(channel_id)}, {'$pull': {'user_ids': int(user_id)}},
        )

    async def req_user_exist(self, channel_id: int, user_id: int):
        try:
            found = await self.rqst_fsub_Channel_data.find_one({
                '_id': int(channel_id), 'user_ids': int(user_id),
            }, {'_id': 1})
            return bool(found)
        except Exception as e:
            print(f"[DB ERROR] req_user_exist: {e}")
            return False

    async def reqChannel_exist(self, channel_id: int):
        return int(channel_id) in await self.show_channels()

    # ═════════════════════════════════════════════════════════════════
    #  TIMERS  (auto-delete + fsub expiry)
    # ═════════════════════════════════════════════════════════════════
    async def set_del_timer(self, value: int):
        value = int(value)
        patch = {"del_timer": value}
        if value > 0:
            patch["del_timer_saved"] = value
        await self._set_settings(patch)

    async def get_del_timer(self):
        doc = await self._get_settings()
        return int(doc.get("del_timer", 0))

    async def get_del_timer_saved(self):
        doc = await self._get_settings()
        return int(doc.get("del_timer_saved", DEFAULT_AUTO_DELETE_TIMER))

    async def get_auto_delete_status(self):
        return (await self.get_del_timer()) > 0

    async def toggle_auto_delete(self, enable: bool):
        if enable:
            saved = await self.get_del_timer_saved()
            await self._set_settings({"del_timer": saved})
        else:
            cur = await self.get_del_timer()
            patch = {"del_timer": 0}
            if cur > 0:
                patch["del_timer_saved"] = cur
            await self._set_settings(patch)

    async def set_fs_timer(self, value: int):
        value = int(value)
        patch = {"forcesub_exp": value}
        if value > 0:
            patch["forcesub_exp_saved"] = value
        await self._set_settings(patch)

    async def get_fs_timer(self):
        doc = await self._get_settings()
        return int(doc.get("forcesub_exp", 0))

    async def get_fs_timer_saved(self):
        doc = await self._get_settings()
        return int(doc.get("forcesub_exp_saved", DEFAULT_FS_EXPIRY_TIMER))

    async def toggle_fs_timer(self, enable: bool):
        if enable:
            saved = await self.get_fs_timer_saved()
            await self._set_settings({"forcesub_exp": saved})
        else:
            cur = await self.get_fs_timer()
            patch = {"forcesub_exp": 0}
            if cur > 0:
                patch["forcesub_exp_saved"] = cur
            await self._set_settings(patch)

    # ═════════════════════════════════════════════════════════════════
    #  AUTO-DELETE QUEUE  (persisted — survives restarts / sleep)
    # ═════════════════════════════════════════════════════════════════
    async def add_autodel(self, chat_id: int, ids: list, delay: int):
        await self.autodel.insert_one({
            "chat_id": int(chat_id),
            "ids": [int(i) for i in ids],
            "due": time.time() + int(delay),
        })

    async def pop_due_autodel(self, limit: int = 100):
        docs = await self.autodel.find(
            {"due": {"$lte": time.time()}}
        ).limit(limit).to_list(length=limit)
        if docs:
            await self.autodel.delete_many({"_id": {"$in": [d["_id"] for d in docs]}})
        return docs

    # ═════════════════════════════════════════════════════════════════
    #  PROTECT CONTENT
    # ═════════════════════════════════════════════════════════════════
    async def get_protect_content(self):
        doc = await self._get_settings()
        return bool(doc.get("protect_content", True))

    async def set_protect_content(self, value: bool):
        await self._set_settings({"protect_content": bool(value)})

    async def toggle_protect_content(self, enable: bool):
        await self._set_settings({"protect_content": bool(enable)})

    # ═════════════════════════════════════════════════════════════════
    #  PREMIUM URL
    # ═════════════════════════════════════════════════════════════════
    async def get_premium_url(self):
        doc = await self._get_settings()
        return doc.get("premium_url", "https://t.me/AdultsArcBot")

    async def set_premium_url(self, url: str):
        await self._set_settings({"premium_url": url.strip()})

    # ═════════════════════════════════════════════════════════════════
    #  CAPTION
    # ═════════════════════════════════════════════════════════════════
    async def set_custom_caption(self, caption: str):
        await self._set_settings({"caption.custom_caption": caption})

    async def get_custom_caption(self):
        doc = await self._get_settings()
        return doc.get("caption", {}).get("custom_caption")

    async def toggle_hide_caption(self, enable: bool):
        await self._set_settings({"caption.hide_caption": bool(enable)})

    async def get_hide_caption(self):
        doc = await self._get_settings()
        return bool(doc.get("caption", {}).get("hide_caption", False))

    # ═════════════════════════════════════════════════════════════════
    #  CHANNEL BUTTON
    # ═════════════════════════════════════════════════════════════════
    async def set_button(self, text: str, url: str):
        await self._set_settings({"button.text": text, "button.url": url})

    async def get_button(self):
        doc = await self._get_settings()
        btn = doc.get("button", {})
        return {
            "text":    btn.get("text", "Join Channel"),
            "url":     btn.get("url", "https://t.me/example"),
            "enabled": bool(btn.get("enabled", False)),
        }

    async def toggle_button(self, enable: bool):
        await self._set_settings({"button.enabled": bool(enable)})

    async def get_button_status(self):
        doc = await self._get_settings()
        return bool(doc.get("button", {}).get("enabled", False))

    # ═════════════════════════════════════════════════════════════════
    #  SHORTENER
    # ═════════════════════════════════════════════════════════════════
    async def set_shortner(self, api: str, url: str):
        await self._set_settings({"shortener.api": api, "shortener.url": url})

    async def get_shortner(self):
        doc = await self._get_settings()
        s = doc.get("shortener", {})
        return {"api": s.get("api", "Not Set"), "url": s.get("url", "Not Set")}

    async def set_shortener_cfg(self, api: str, url: str, tutorial: str = None):
        patch = {"shortener.api": api, "shortener.url": url}
        if tutorial is not None:
            patch["shortener.tutorial"] = tutorial
        await self._set_settings(patch)

    async def get_shortener_cfg(self):
        doc = await self._get_settings()
        s = doc.get("shortener", {})
        return {
            "api":      s.get("api", "Not Set"),
            "url":      s.get("url", "Not Set"),
            "tutorial": s.get("tutorial", "Not Set"),
            "enabled":  bool(s.get("enabled", False)),
        }

    async def toggle_shortner(self, enable: bool):
        await self._set_settings({"shortener.enabled": bool(enable)})

    async def get_shortner_status(self):
        doc = await self._get_settings()
        return bool(doc.get("shortener", {}).get("enabled", False))

    # ═════════════════════════════════════════════════════════════════
    #  TUTORIAL
    # ═════════════════════════════════════════════════════════════════
    async def set_tutorial(self, url: str):
        await self._set_settings({"shortener.tutorial": url})

    async def get_tutorial(self):
        doc = await self._get_settings()
        return doc.get("shortener", {}).get("tutorial", "https://t.me/example")

    # ═════════════════════════════════════════════════════════════════
    #  VERIFICATION
    # ═════════════════════════════════════════════════════════════════
    async def set_verification_cfg(self, api: str, url: str, tutorial: str = None):
        patch = {"verification.api": api, "verification.url": url}
        if tutorial is not None:
            patch["verification.tutorial"] = tutorial
        await self._set_settings(patch)

    async def get_verification_cfg(self):
        doc = await self._get_settings()
        v = doc.get("verification", {})
        return {
            "api":      v.get("api", "Not Set"),
            "url":      v.get("url", "Not Set"),
            "tutorial": v.get("tutorial", "Not Set"),
            "enabled":  bool(v.get("enabled", False)),
            "duration": int(v.get("duration", 86400)),
        }

    async def toggle_verification(self, enable: bool):
        await self._set_settings({"verification.enabled": bool(enable)})

    async def verification_status(self):
        doc = await self._get_settings()
        return bool(doc.get("verification", {}).get("enabled", False))

    async def set_verify_expire(self, duration: int):
        await self._set_settings({"verification.duration": int(duration)})

    async def get_verify_expire(self):
        doc = await self._get_settings()
        return int(doc.get("verification", {}).get("duration", 86400))

    # ═════════════════════════════════════════════════════════════════
    #  PER-USER VERIFY STATUS
    # ═════════════════════════════════════════════════════════════════
    async def db_verify_status(self, user_id):
        u = await self.user_data.find_one({'_id': user_id})
        return u.get('verify_status', default_verify.copy()) if u else default_verify.copy()

    async def db_update_verify_status(self, user_id, verify):
        await self.user_data.update_one(
            {'_id': user_id}, {'$set': {'verify_status': verify}},
        )

    async def get_verify_status(self, user_id):
        return await self.db_verify_status(user_id)

    async def update_verify_status(self, user_id,
                                   verify_token="", is_verified=False,
                                   verified_time=0, link=""):
        cur = await self.db_verify_status(user_id)
        cur['verify_token']  = verify_token
        cur['is_verified']   = is_verified
        cur['verified_time'] = verified_time
        cur['link']          = link
        await self.db_update_verify_status(user_id, cur)
