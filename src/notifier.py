"""Phone notifications through ntfy.

ntfy (say "notify") is a free service that pushes a short message to an app
on your phone. The monitor uses it to tell you that a paper trade is waiting
for your decision. A notification only tells you. It cannot approve anything.

How to set it up:
1. Install the ntfy app on your phone.
2. Invent a long, hard-to-guess topic name, for example
   my-paper-bot-7f3k9x2q8m. In the app, subscribe to that topic.
3. Put the same name in your .env file:  NTFY_TOPIC=my-paper-bot-7f3k9x2q8m

Why the topic must be hard to guess: on the public ntfy server, anyone who
knows a topic name can read its messages and send messages to it. Treat the
topic like a password and keep it in .env only.

Because of that, never trust a notification by itself. Always look at the
real pending trade (python src/approve_trade.py) before you decide.

If NTFY_TOPIC is not set, notifications are simply skipped and the bot
carries on.

To send yourself a test notification, run:

    python src/notifier.py
"""

# These lines let you run this file with "python src/notifier.py".
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import os
import re
import urllib.error
import urllib.request

from dotenv import load_dotenv

from src.logger import hide_secrets, log_error

# Read the .env file so os.getenv() below can see NTFY_TOPIC.
load_dotenv()

DEFAULT_SERVER = "https://ntfy.sh"
# A topic may only use letters, digits, "-" and "_".
TOPIC_PATTERN = re.compile(r"[A-Za-z0-9_-]{1,64}")
# How long to wait for the ntfy server before giving up, in seconds.
TIMEOUT_SECONDS = 10


def send_notification(title, message):
    """Send one notification to your phone. Returns True if it was sent.

    This never raises an error: a notification that fails must not stop the
    monitor. A failure is printed and logged instead.
    """
    topic = (os.getenv("NTFY_TOPIC") or "").strip()
    server = (os.getenv("NTFY_SERVER") or "").strip().rstrip("/") or DEFAULT_SERVER

    # --- No topic means notifications are switched off ---
    if not topic:
        print("        (No phone notification: NTFY_TOPIC is not set in your .env file.)")
        return False
    if not TOPIC_PATTERN.fullmatch(topic):
        print("        (No phone notification: NTFY_TOPIC may only use letters, digits, - and _.)")
        log_error("NTFY_TOPIC has characters that are not allowed", location="notifier.send_notification")
        return False

    # --- Only send over a protected connection ---
    # "https" means the message is scrambled on its way. Plain "http" is only
    # accepted for a server on this same computer, which is used for testing.
    is_local = server.startswith(("http://localhost", "http://127.0.0.1"))
    if not server.startswith("https://") and not is_local:
        print("        (No phone notification: NTFY_SERVER must start with https://.)")
        log_error("NTFY_SERVER does not start with https://", location="notifier.send_notification")
        return False

    # --- Send the message ---
    request = urllib.request.Request(
        f"{server}/{topic}",
        data=message.encode("utf-8"),
        headers={"Title": title, "Tags": "bell"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            sent = 200 <= response.status < 300
    except (urllib.error.URLError, OSError, ValueError) as error:
        # hide_secrets keeps the topic name out of the screen and the log.
        details = hide_secrets(error)
        print(f"        (The phone notification could not be sent: {details})")
        log_error(f"Notification failed: {details}", location="notifier.send_notification")
        return False
    if not sent:
        log_error("The notification server did not accept the message", location="notifier.send_notification")
    return sent


def notify_pending_trade(pending):
    """Tell your phone that a paper trade is waiting for your decision.

    The message says what is proposed and how to decide. It holds no account
    details and no keys.
    """
    title = "Paper trade waiting for your decision"
    message = (
        f"{pending['side']} {pending['quantity']} share(s) of {pending['symbol']} "
        f"at about ${pending['price']:,.2f}. Paper trading only, simulated money. "
        "Nothing has been ordered. Open your Claude Remote Control session, "
        "check the pending trade, then reply APPROVE or REJECT."
    )
    return send_notification(title, message)


# --- Simple test ---
# This part only runs when you start this file directly with:
#     python src/notifier.py
if __name__ == "__main__":
    if send_notification("Test from your paper trading bot", "If you can read this, notifications work."):
        print("Test notification sent. Check your phone.")
    else:
        print("No notification was sent. See the message above.")
