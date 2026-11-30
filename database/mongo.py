# database/mongo.py
# ONE shared Mongo client for the whole process (all bots, all helpers).
import motor.motor_asyncio
from config import DB_URI

_client = None


def get_client():
    global _client
    if _client is None:
        _client = motor.motor_asyncio.AsyncIOMotorClient(
            DB_URI,
            maxPoolSize=20,
            serverSelectionTimeoutMS=15000,
        )
    return _client
