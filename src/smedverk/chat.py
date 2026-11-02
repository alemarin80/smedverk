"""Optional chat channel (Telegram). Off unless ~/.config/smedverk/telegram.json exists. Standard library only.

The file holds {"token": "<from BotFather>", "user_id": 123456789}. Only messages from that user id are ever read.
"""
from __future__ import annotations

import json
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

CONFIG = Path.home() / ".config" / "smedverk" / "telegram.json"
YES = {"y", "yes", "ok", "approve", "go", "ja"}


class Telegram:
    def __init__(self, token: str, user_id: int, api: str = "https://api.telegram.org"):
        self.token, self.user_id, self.api = token, int(user_id), api
        self.offset = 0

    def _call(self, method: str, **params) -> dict:
        data = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"{self.api}/bot{self.token}/{method}", data, timeout=60) as r:
            return json.load(r)

    def send(self, text: str) -> None:
        for i in range(0, len(text), 3500):  # Telegram's limit is 4096 characters
            self._call("sendMessage", chat_id=self.user_id, text=text[i:i + 3500])

    def poll(self, wait_s: int = 30) -> list[str]:
        """New texts from the allowed user. Messages from anyone else are dropped and never answered."""
        updates = self._call("getUpdates", offset=self.offset, timeout=wait_s).get("result", [])
        texts = []
        for u in updates:
            self.offset = u["update_id"] + 1
            msg = u.get("message") or {}
            if msg.get("from", {}).get("id") == self.user_id and msg.get("text"):
                texts.append(msg["text"].strip())
        return texts

    def ask(self, question: str, wait_s: int = 3600) -> bool:
        """Sends a yes/no question; True only for an explicit yes within wait_s."""
        self.send(question + " (reply yes or no)")
        deadline = time.time() + wait_s
        while time.time() < deadline:
            for text in self.poll(30):
                return text.lower() in YES
        self.send("No answer in time; stopping here.")
        return False


def load_telegram() -> Telegram | None:
    if not CONFIG.exists():
        return None
    if CONFIG.stat().st_mode & 0o077:
        sys.exit(f"{CONFIG} is readable by other users; run: chmod 600 {CONFIG}")
    cfg = json.loads(CONFIG.read_text())
    return Telegram(cfg["token"], cfg["user_id"])
