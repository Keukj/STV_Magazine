"""공통 유틸: 로그, HTTP, 시간, 제목 정규화."""
from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import time
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from pathlib import Path

import requests

KST = timezone(timedelta(hours=9))
ROOT = Path(__file__).resolve().parent.parent
CONFIG_DIR = ROOT / "config"
DATA_DIR = ROOT / "data"

log = logging.getLogger("stv")

_session = requests.Session()
_session.headers.update({"User-Agent": "Mozilla/5.0 (compatible; STV-Magazine/1.0)"})


def setup_logging() -> None:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"),
                        format="%(asctime)s %(levelname)s %(message)s")


def http_get(url: str, *, params=None, timeout=30, retries=3, backoff=2.0) -> requests.Response:
    last = None
    for i in range(retries):
        try:
            r = _session.get(url, params=params, timeout=timeout)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}")
            return r
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(backoff * (i + 1))
    raise RuntimeError(f"GET 실패: {url} ({last})")


def http_post_json(url: str, payload: dict, *, headers=None, timeout=60, retries=3) -> dict:
    last = None
    for i in range(retries):
        try:
            r = _session.post(url, json=payload, headers=headers or {}, timeout=timeout)
            if r.status_code == 429 or r.status_code >= 500:
                raise requests.HTTPError(f"HTTP {r.status_code}: {r.text[:200]}")
            r.raise_for_status()
            return r.json()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(3 * (i + 1))
    raise RuntimeError(f"POST 실패: {url.split('?')[0]} ({last})")


def now_kst() -> datetime:
    return datetime.now(KST)


def to_kst_iso(dt: datetime) -> str:
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(KST).isoformat(timespec="minutes")


def load_json(path: Path, default=None):
    if not path.exists():
        return default
    with path.open(encoding="utf-8") as f:
        return json.load(f)


def save_json(path: Path, obj, *, compact=False) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as f:
        if compact:
            json.dump(obj, f, ensure_ascii=False, separators=(",", ":"))
        else:
            json.dump(obj, f, ensure_ascii=False, indent=1)
    tmp.replace(path)


def make_id(*parts: str) -> str:
    return hashlib.sha1("|".join(parts).encode("utf-8")).hexdigest()[:16]


_norm_re = re.compile(r"[\s\W_]+", re.UNICODE)
_bracket_re = re.compile(r"[\[\(【<〈「『][^\]\)】>〉」』]{0,20}[\]\)】>〉」』]")


def norm_title(t: str) -> str:
    t = _bracket_re.sub(" ", t or "")
    return _norm_re.sub("", t).lower()


def similar(a: str, b: str) -> float:
    a, b = norm_title(a), norm_title(b)
    if not a or not b:
        return 0.0
    if a in b or b in a:
        return 1.0
    return SequenceMatcher(None, a, b).ratio()
