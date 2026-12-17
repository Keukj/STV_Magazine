"""텔레그램 봇 발송."""
from __future__ import annotations

import os

from .util import http_post_json, log


def available() -> bool:
    return bool(os.environ.get("TELEGRAM_BOT_TOKEN") and os.environ.get("TELEGRAM_CHAT_ID"))


def send(text: str) -> bool:
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    chat = os.environ.get("TELEGRAM_CHAT_ID")
    if not token or not chat:
        log.info("텔레그램 설정 없음: 발송 생략")
        return False
    url = f"https://api.telegram.org/bot{token}/sendMessage"
    ok = True
    for chunk in _chunks(text, 3900):
        try:
            http_post_json(url, {"chat_id": chat, "text": chunk, "parse_mode": "HTML",
                                 "disable_web_page_preview": True})
        except Exception as e:  # noqa: BLE001
            # 토큰이 오류 메시지에 섞이지 않도록 URL을 기록하지 않는다
            log.warning("텔레그램 발송 실패: %s", str(e).replace(token, "***"))
            ok = False
    return ok


def _chunks(s: str, n: int):
    buf = ""
    for line in s.split("\n"):
        if len(buf) + len(line) + 1 > n:
            yield buf
            buf = ""
        buf += line + "\n"
    if buf.strip():
        yield buf
