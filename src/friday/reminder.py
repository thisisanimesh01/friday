import time
import requests
import threading
import os
from datetime import datetime

from dotenv import load_dotenv

from friday.runtime_mode import is_online_mode

load_dotenv()

BOT_TOKEN = os.getenv("BOT")


def set_reminder(reminder_time, message):
    def reminder_thread():
        while True:
            now = datetime.now().strftime("%H:%M")
            if now == reminder_time:
                print(f"\nReminder: {message}", flush=True)
                break
            time.sleep(30)

    threading.Thread(target=reminder_thread, daemon=True).start()

def send_telegram_to(chat_id, message) -> bool:
    """Send an explicitly requested Telegram message while in online mode."""
    if not is_online_mode() or not BOT_TOKEN:
        return False
    try:
        url = f"https://api.telegram.org/bot{BOT_TOKEN}/sendMessage"
        response = requests.post(
            url, data={"chat_id": chat_id, "text": message}, timeout=8, allow_redirects=False,
        )
        return response.status_code == 200 and response.json().get("ok") is True
    except (requests.RequestException, ValueError):
        return False
