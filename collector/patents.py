"""특허(KIPRIS Plus) — 추후 연결.

KIPRIS_API_KEY가 GitHub Secrets에 등록되면 이 모듈을 구현해 주 1회 수집한다.
지금은 아무것도 하지 않고, 화면에는 '특허 정보 준비 중'으로 표시된다.
"""
from __future__ import annotations

import os


def available() -> bool:
    return bool(os.environ.get("KIPRIS_API_KEY"))


def collect(companies: list[dict]) -> dict:
    return {}
