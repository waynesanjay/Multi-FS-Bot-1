import motor.motor_asyncio
from config import DB_URI, DB_NAME
from pytz import timezone
from datetime import datetime, timedelta

# Create an async client with Motor
dbclient = motor.motor_asyncio.AsyncIOMotorClient(DB_URI)
database = dbclient[DB_NAME]
collection = database['premium-users']

IST = timezone("Asia/Kolkata")


# ═══════════════════════════════════════════════════════════════════
#  BASIC HELPERS
# ═══════════════════════════════════════════════════════════════════
async def is_premium_user(user_id):
    user = await collection.find_one({"user_id": user_id})
    return user is not None


async def remove_premium(user_id):
    await collection.delete_one({"user_id": user_id})


async def count_premium_users() -> int:
    return await collection.count_documents({})


# ═══════════════════════════════════════════════════════════════════
#  EXPIRY CLEANUP  (Option 1 — bulk delete, no full scan)
# ═══════════════════════════════════════════════════════════════════
async def remove_expired_users():
    now_iso = datetime.now(IST).isoformat()
    await collection.delete_many({"expiration_timestamp": {"$lte": now_iso}})


# ═══════════════════════════════════════════════════════════════════
#  LIST  (used by "View List" in premium panel — full details)
# ═══════════════════════════════════════════════════════════════════
async def list_premium_users():
    premium_users = collection.find({})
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


# ═══════════════════════════════════════════════════════════════════
#  ADD PREMIUM
# ═══════════════════════════════════════════════════════════════════
async def add_premium(user_id, time_value, time_unit):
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

    await collection.update_one(
        {"user_id": user_id},
        {"$set": premium_data},
        upsert=True
    )

    formatted_expiration = expiration_time.strftime('%Y-%m-%d %H:%M:%S %p IST')
    return formatted_expiration


# ═══════════════════════════════════════════════════════════════════
#  CHECK PLAN  (with early-warning notifications)
# ═══════════════════════════════════════════════════════════════════
async def check_user_plan(user_id):
    """
    Returns a status string for /profile.

    Branches:
      • No record              → "No active plan."
      • Already expired        → "Your premium plan has expired."
      • Expiring in < 1 hour   → "⚠️ Expires in Xm Ys — renew now!"
      • Expiring in < 1 day    → "⚠️ Expires in Xh Ym — renew soon!"
      • Active (≥ 1 day left)  → "Your premium plan is active. Xd Yh Zm Ws left."
    """
    user = await collection.find_one({"user_id": user_id})
    if not user:
        return "No active plan."

    expiration_timestamp = user["expiration_timestamp"]
    expiration_time = datetime.fromisoformat(expiration_timestamp).astimezone(IST)
    remaining_time = expiration_time - datetime.now(IST)
    total_seconds = int(remaining_time.total_seconds())

    # already expired
    if total_seconds <= 0:
        return "Your premium plan has expired."

    days = remaining_time.days
    hours = remaining_time.seconds // 3600
    minutes = (remaining_time.seconds // 60) % 60
    seconds = remaining_time.seconds % 60

    # ⚠️ less than 1 hour left
    if total_seconds < 3600:
        return (
            f"⚠️ Expires in {minutes}m {seconds}s — renew now to keep access!"
        )

    # ⚠️ less than 1 day left
    if total_seconds < 86400:
        return (
            f"⚠️ Expires in {hours}h {minutes}m — renew soon to avoid interruption!"
        )

    # active, plenty of time
    return f"Your premium plan is active. {days}d {hours}h {minutes}m {seconds}s left."
