# database/db_premium.py
from pytz import timezone
from datetime import datetime, timedelta

from database.mongo import get_client

IST = timezone("Asia/Kolkata")


# ═══════════════════════════════════════════════════════════════════
#  PREMIUM DB  (per-bot — pass bot_id at construction)
# ═══════════════════════════════════════════════════════════════════
class PremiumDB:

    def __init__(self, DB_URI, DB_NAME, bot_id: str):
        self.dbclient = get_client()          # shared client
        self.database = self.dbclient[DB_NAME]
        self.bot_id = bot_id
        self.collection = self.database[f'premium-users_{bot_id}']

    async def is_premium_user(self, user_id):
        user = await self.collection.find_one({"user_id": user_id}, {"_id": 1})
        return user is not None

    async def remove_premium(self, user_id):
        await self.collection.delete_one({"user_id": user_id})

    async def count_premium_users(self) -> int:
        return await self.collection.count_documents({})

    async def remove_expired_users(self):
        now_iso = datetime.now(IST).isoformat()
        await self.collection.delete_many({"expiration_timestamp": {"$lte": now_iso}})

    async def list_premium_users(self):
        premium_users = self.collection.find({})
        premium_user_list = []

        async for user in premium_users:
            user_id = user["user_id"]
            expiration_timestamp = user["expiration_timestamp"]

            expiration_time = datetime.fromisoformat(expiration_timestamp).astimezone(IST)
            remaining_time = expiration_time - datetime.now(IST)

            if remaining_time.total_seconds() > 0:
                days, hours, minutes, seconds = (
                    remaining_time.days,
                    remaining_time.seconds // 3600,
                    (remaining_time.seconds // 60) % 60,
                    remaining_time.seconds % 60,
                )
                expiry_info = f"{days}d {hours}h {minutes}m {seconds}s left"
                formatted_expiry_time = expiration_time.strftime('%Y-%m-%d %H:%M:%S %p IST')
                premium_user_list.append(
                    f"UserID: {user_id} - Expiry: {expiry_info} (Expires at {formatted_expiry_time})"
                )

        return premium_user_list

    async def add_premium(self, user_id, time_value, time_unit):
        time_unit = time_unit.lower()
        now = datetime.now(IST)

        if time_unit == 's':
            expiration_time = now + timedelta(seconds=time_value)
        elif time_unit == 'm':
            expiration_time = now + timedelta(minutes=time_value)
        elif time_unit == 'h':
            expiration_time = now + timedelta(hours=time_value)
        elif time_unit == 'd':
            expiration_time = now + timedelta(days=time_value)
        elif time_unit == 'y':
            expiration_time = now + timedelta(days=365 * time_value)
        else:
            raise ValueError("Invalid time unit. Use 's', 'm', 'h', 'd', or 'y'.")

        premium_data = {
            "user_id": user_id,
            "expiration_timestamp": expiration_time.isoformat(),
        }

        await self.collection.update_one(
            {"user_id": user_id},
            {"$set": premium_data},
            upsert=True
        )

        return expiration_time.strftime('%Y-%m-%d %H:%M:%S %p IST')

    async def check_user_plan(self, user_id):
        user = await self.collection.find_one({"user_id": user_id})
        if not user:
            return "No active plan."

        expiration_time = datetime.fromisoformat(user["expiration_timestamp"]).astimezone(IST)
        remaining_time = expiration_time - datetime.now(IST)
        total_seconds = int(remaining_time.total_seconds())

        if total_seconds <= 0:
            return "Your premium plan has expired."

        days = remaining_time.days
        hours = remaining_time.seconds // 3600
        minutes = (remaining_time.seconds // 60) % 60
        seconds = remaining_time.seconds % 60

        if total_seconds < 3600:
            return f"⚠️ Expires in {minutes}m {seconds}s — renew now to keep access!"

        if total_seconds < 86400:
            return f"⚠️ Expires in {hours}h {minutes}m — renew soon to avoid interruption!"

        return f"Your premium plan is active. {days}d {hours}h {minutes}m {seconds}s left."
