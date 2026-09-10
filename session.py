import asyncio
import json
import os

SESSION_FILE = os.path.join(os.getcwd(), ".mini-session.json")


async def save_session(messages):
    try:
        def _write():
            with open(SESSION_FILE, "w", encoding="utf-8") as f:
                json.dump(messages, f, indent=2, ensure_ascii=False)
        await asyncio.to_thread(_write)
    except Exception:
        pass


async def load_session():
    if not os.path.exists(SESSION_FILE):
        return None
    try:
        def _read():
            with open(SESSION_FILE, encoding="utf-8") as f:
                return json.load(f)
        return await asyncio.to_thread(_read)
    except Exception:
        return None