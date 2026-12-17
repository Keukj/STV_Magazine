"""데이터 저장: data/items/YYYY-MM.json (월별), index.json 등."""
from __future__ import annotations

from collections import defaultdict

from .util import DATA_DIR, load_json, save_json

ITEMS_DIR = DATA_DIR / "items"


def load_items() -> dict[str, dict]:
    items: dict[str, dict] = {}
    if ITEMS_DIR.exists():
        for p in sorted(ITEMS_DIR.glob("*.json")):
            for it in load_json(p, []) or []:
                items[it["id"]] = it
    return items


def save_items(items: dict[str, dict]) -> list[dict]:
    by_month: dict[str, list] = defaultdict(list)
    for it in items.values():
        by_month[it["published"][:7]].append(it)
    ITEMS_DIR.mkdir(parents=True, exist_ok=True)
    months = []
    for m, lst in sorted(by_month.items()):
        lst.sort(key=lambda x: x["published"], reverse=True)
        save_json(ITEMS_DIR / f"{m}.json", lst, compact=True)
        months.append({"month": m, "count": len(lst), "file": f"items/{m}.json"})
    # 더 이상 쓰이지 않는 월 파일 정리
    keep = {f"{x['month']}.json" for x in months}
    for p in ITEMS_DIR.glob("*.json"):
        if p.name not in keep:
            p.unlink()
    return sorted(months, key=lambda x: x["month"], reverse=True)
