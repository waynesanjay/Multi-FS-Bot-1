# broadcast_core.py
# Shared broadcast engine: bounded concurrency, FloodWait-safe,
# and ONE light deleter task for auto-delete broadcasts.
import asyncio
import time
from collections import deque

from pyrogram.errors import FloodWait, UserIsBlocked, InputUserDeactivated

CONCURRENCY = 8      # parallel sends per bot (keep low on 0.1 vCPU)
SEND_DELAY  = 0.05   # pause after each send inside a worker

_tasks = set()


def spawn(coro):
    """Run a coroutine in the background and keep a reference to it."""
    t = asyncio.create_task(coro)
    _tasks.add(t)
    t.add_done_callback(_tasks.discard)
    return t


def flood_seconds(e) -> int:
    return int(getattr(e, "value", None) or getattr(e, "x", None) or 1)


async def _deleter(client, dq: deque, state: dict):
    """Deletes broadcast messages when their time is up (sends are in time order)."""
    while True:
        if not dq:
            if state["done"]:
                return
            await asyncio.sleep(1)
            continue
        due, chat_id, mid = dq[0]
        delay = due - time.time()
        if delay > 0:
            await asyncio.sleep(min(delay, 5))
            continue
        dq.popleft()
        try:
            await client.delete_messages(chat_id, mid)
        except FloodWait as e:
            dq.appendleft((due, chat_id, mid))
            await asyncio.sleep(flood_seconds(e) + 1)
        except Exception:
            pass
        await asyncio.sleep(0.05)


async def run_broadcast(client, users, send, auto_delete=None):
    """
    client      : the bot that sends (used for db cleanup + deletes)
    users       : list of chat ids
    send(chat_id): coroutine returning the sent Message (or None)
    Returns dict: total / successful / blocked / deleted / failed
    """
    stats = {"total": 0, "successful": 0, "blocked": 0, "deleted": 0, "failed": 0}
    queue = asyncio.Queue()
    for u in users:
        queue.put_nowait(u)

    dq = deque()
    state = {"done": False}
    if auto_delete:
        spawn(_deleter(client, dq, state))

    async def worker():
        while True:
            try:
                chat_id = queue.get_nowait()
            except asyncio.QueueEmpty:
                return
            stats["total"] += 1
            for attempt in range(2):
                try:
                    sent = await send(chat_id)
                    stats["successful"] += 1
                    if auto_delete and sent is not None:
                        dq.append((time.time() + auto_delete, chat_id, sent.id))
                    break
                except FloodWait as e:
                    await asyncio.sleep(flood_seconds(e) + 1)
                    if attempt == 1:
                        stats["failed"] += 1
                except UserIsBlocked:
                    try:
                        await client.db.del_user(chat_id)
                    except Exception:
                        pass
                    stats["blocked"] += 1
                    break
                except InputUserDeactivated:
                    try:
                        await client.db.del_user(chat_id)
                    except Exception:
                        pass
                    stats["deleted"] += 1
                    break
                except Exception as e:
                    print(f"[{client.bot_id}] broadcast failed for {chat_id}: {e}")
                    stats["failed"] += 1
                    break
            await asyncio.sleep(SEND_DELAY)

    await asyncio.gather(*[worker() for _ in range(CONCURRENCY)])
    state["done"] = True
    return stats
