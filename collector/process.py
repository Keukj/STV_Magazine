"""가공: 유형 분류(규칙), 중복 기사 묶기."""
from __future__ import annotations

from datetime import datetime, timedelta

from .util import similar

ORDER = ["report", "earnings", "order", "invest", "patent"]


def classify_rule(item: dict, types: list[dict]) -> str | None:
    if item.get("kind") == "disclosure":
        return "disclosure"
    title = item["title"].lower()
    kw = {t["id"]: [k.lower() for k in t.get("keywords", [])] for t in types}
    if item.get("kind") == "report" and any(k in title for k in kw.get("report", [])):
        return "report"
    for tid in ORDER:
        if tid == "report" and item.get("kind") != "report":
            # 일반 뉴스에서 '목표주가' 등이 보이면 리포트로 본다
            if any(k in title for k in ("목표주가", "투자의견")):
                return "report"
            continue
        if any(k in title for k in kw.get(tid, [])):
            return tid
    return None


def _dt(s: str) -> datetime:
    return datetime.fromisoformat(s)


def dedupe(new_items: list[dict], recent_existing: list[dict], *, window_days: int, threshold: float) -> list[dict]:
    """새 항목을 기존(최근) 항목·서로와 비교해 같은 내용이면 대표 항목의 related에 붙인다.

    반환: 실제로 새로 추가할 대표 항목 목록. (기존 항목은 제자리에서 related가 갱신됨)
    공시(DART)는 묶지 않는다.
    """
    pool = [it for it in recent_existing if it.get("kind") != "disclosure"]
    kept: list[dict] = []
    window = timedelta(days=window_days)
    for it in sorted(new_items, key=lambda x: x["published"]):
        if it.get("kind") == "disclosure":
            kept.append(it)
            continue
        target = None
        t_it = _dt(it["published"])
        for cand in pool + kept:
            if cand.get("kind") == "disclosure":
                continue
            if abs(_dt(cand["published"]) - t_it) > window:
                continue
            if not set(cand["company_ids"]) & set(it["company_ids"]):
                continue
            if similar(cand["title_orig"], it["title_orig"]) >= threshold:
                target = cand
                break
        if target is None:
            it.setdefault("related", [])
            kept.append(it)
            continue
        rel = target.setdefault("related", [])
        links = {r["link"] for r in rel} | {target["link"]}
        if it["link"] not in links:
            rel.append({"title": it["title"], "source": it["source"], "link": it["link"], "published": it["published"]})
        target["company_ids"] = sorted(set(target["company_ids"]) | set(it["company_ids"]))
    return kept
