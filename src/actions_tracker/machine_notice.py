"""One Telegram line when the standby collector takes over or hands back (scripts/auto_update.sh)."""

import sys
from pathlib import Path

from actions_tracker.alerts import load_telegram, send_telegram


def main(argv: list[str]) -> int:
    text = " ".join(argv).strip()
    token, chat = load_telegram(Path.cwd())
    if not text or not token or not chat:
        return 1
    send_telegram(token, chat, text, attempts=2)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
