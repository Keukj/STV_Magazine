"""STV Magazine 일일 수집 실행.

사용법:
  python -m collector.main                # 전체 실행 (수집 + 저장 + 텔레그램)
  python -m collector.main --no-telegram  # 텔레그램 발송 없이
  python -m collector.main --limit 3      # 앞의 3개 업체만 (테스트용)

환경변수(GitHub Secrets): DART_API_KEY, GEMINI_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID,
                          SITE_URL(선택), GEMINI_MODEL(선택), KIPRIS_API_KEY(추후)
"""
from __future__ import annotations

import argparse
import html
import os
import sys
import time
from datetime import timedelta

from . import dart, gemini, google_news, patents, store, telegram
from .process import classify_rule, dedupe
from .util import CONFIG_DIR, DATA_DIR, load_json, log, now_kst, save_json, setup_logging

WEEKDAY = "월화수목금토일"
PUBLIC_DROP = {"keywords", "note", "dart_names"}


def collect_news(companies, settings, days, errors):
    ns = settings["news"]
    found: dict[str, dict] = {}
    for co in companies:
        for lang in co.get("langs", ["ko"]):
            ed = ns["editions"].get(lang)
            if not ed:
                continue
            q = google_news.build_query(co, days, use_require=(lang == "ko"))
            res = google_news.fetch(q, ed, lang, ns["max_items_per_query"])
            if res is None:
                errors.append(f"뉴스 {co['name']}({lang})")
            for it in res or []:
                if not google_news.relevant(it, co):
                    continue
                cur = found.setdefault(it["id"], {**it, "company_ids": []})
                if co["id"] not in cur["company_ids"]:
                    cur["company_ids"].append(co["id"])
            time.sleep(1.0)
        if co.get("stock_code"):  # 상장사: 증권사 리포트 관련 기사
            q = google_news.build_query(co, days, suffix=ns["report_query_suffix"], use_require=False)
            for it in google_news.fetch(q, ns["editions"]["ko"], "ko", 20) or []:
                if not google_news.relevant(it, co):
                    continue
                it["kind"] = "report"
                cur = found.setdefault(it["id"], {**it, "company_ids": []})
                if cur.get("kind") == "news":
                    cur["kind"] = "report"
                if co["id"] not in cur["company_ids"]:
                    cur["company_ids"].append(co["id"])
            time.sleep(1.0)
    log.info("뉴스 후보 %d건", len(found))
    return found


def collect_dart(companies, settings, days, finance_cache, errors):
    key = os.environ.get("DART_API_KEY")
    if not key:
        log.info("DART 키 없음: 공시 생략")
        return {}, {}
    try:
        corp = dart.load_corp_codes(key)
    except Exception as e:  # noqa: BLE001
        errors.append(f"DART 고유번호 ({e})")
        return {}, {}
    mapping = dart.map_companies(companies, corp)
    found: dict[str, dict] = {}
    year = settings["dart"]["finance_year"]
    if year == "auto":  # 사업보고서는 3월 말 제출: 4월부터 직전 연도, 그 전에는 전전 연도
        n = now_kst()
        year = n.year - 1 if n.month >= 4 else n.year - 2
    for co in companies:
        cc = mapping.get(co["id"])
        if not cc:
            continue
        try:
            for it in dart.disclosures(key, cc, max(days, settings["dart"]["disclosure_lookback_days"])):
                it["company_ids"] = [co["id"]]
                found[it["id"]] = it
        except Exception as e:  # noqa: BLE001
            errors.append(f"DART 공시 {co['name']} ({e})")
        fc = finance_cache.get(co["id"])
        if not fc or fc.get("year", 0) < year:
            try:
                fin = dart.finance(key, cc, year) or (dart.finance(key, cc, year - 1) if not fc else None)
                if fin:
                    finance_cache[co["id"]] = fin
            except Exception as e:  # noqa: BLE001
                errors.append(f"DART 재무 {co['name']} ({e})")
        time.sleep(0.3)
    log.info("공시 후보 %d건", len(found))
    return found, mapping


def enrich_types(new_items, settings, names_by_id):
    types = settings["types"]
    need_ai = []
    for it in new_items:
        t = classify_rule(it, types)
        it["type"] = t
        it["type_source"] = "rule" if t else None
        if it["lang"] != "ko" or t is None:
            need_ai.append({"id": it["id"], "lang": it["lang"], "title": it["title_orig"],
                            "company": ", ".join(names_by_id.get(c, c) for c in it["company_ids"])})
    ai = gemini.translate_and_classify(need_ai) if (need_ai and gemini.available()) else {}
    for it in new_items:
        r = ai.get(it["id"])
        if r:
            if it["lang"] != "ko" and r.get("ko"):
                it["title"] = r["ko"]
            if it["type"] is None and r.get("type"):
                it["type"], it["type_source"] = r["type"], "ai"
        if it["type"] is None:
            it["type"], it["type_source"] = "people", "default"


def build_telegram(run_dt, new_items, companies_by_id, settings, site_url):
    labels = {t["id"]: t["label"] for t in settings["types"]}
    def view(it):
        return {"type_label": labels.get(it["type"], ""), "title": it["title"], "source": it["source"],
                "companies": ", ".join(companies_by_id[c]["name"] for c in it["company_ids"] if c in companies_by_id)}
    scm = [it for it in new_items if any(companies_by_id.get(c, {}).get("segment") == "SCM" for c in it["company_ids"])]
    comp = [it for it in new_items if it not in scm]
    prio = {"earnings": 0, "order": 1, "invest": 2, "disclosure": 3, "report": 4, "people": 5}
    scm.sort(key=lambda x: (prio.get(x["type"], 9), x["published"]))
    comp.sort(key=lambda x: (prio.get(x["type"], 9), x["published"]))
    date_label = f"{run_dt:%m/%d}({WEEKDAY[run_dt.weekday()]})"
    body = gemini.briefing(date_label, [view(x) for x in scm], [view(x) for x in comp]) if gemini.available() else None
    if not body:  # 규칙 기반 대체 요약
        cnt = {}
        for it in new_items:
            cnt[labels.get(it["type"], "기타")] = cnt.get(labels.get(it["type"], "기타"), 0) + 1
        body = "• 오늘 신규 " + str(len(new_items)) + "건: " + ", ".join(f"{k} {v}" for k, v in cnt.items())
    lines = [f"<b>📰 STV Magazine · {date_label} 아침 브리핑</b>", "", html.escape(body), ""]
    top = (scm[:6] + comp[:4])
    if top:
        lines.append("<b>주요 소식</b>")
        for it in top:
            v = view(it)
            lines.append(f"• [{v['type_label']}] {html.escape(v['companies'])}: "
                         f"<a href=\"{html.escape(it['link'])}\">{html.escape(it['title'][:80])}</a>")
        lines.append("")
    lines.append(f"신규 {len(new_items)}건 (SCM {len(scm)} · 경쟁사 {len(comp)})")
    if site_url:
        lines.append(f"<a href=\"{html.escape(site_url)}\">▶ 전체 보기</a>")
    return "\n".join(lines), body


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-telegram", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    args = ap.parse_args(argv)
    setup_logging()

    settings = load_json(CONFIG_DIR / "settings.json")
    companies = load_json(CONFIG_DIR / "companies.json")
    tree = load_json(CONFIG_DIR / "tree.json")
    if args.limit:
        companies = companies[: args.limit]
    by_id = {c["id"]: c for c in companies}
    names = {c["id"]: c["name"] for c in companies}

    run_dt = now_kst()
    run_date = run_dt.date().isoformat()
    errors: list[str] = []

    existing = store.load_items()
    first_run = not existing
    days = settings["news"]["first_run_lookback_days"] if first_run else settings["news"]["lookback_days"]
    log.info("실행 %s (첫 실행=%s, 조회 %d일)", run_dt.isoformat(timespec="minutes"), first_run, days)

    finance_cache = load_json(DATA_DIR / "finance.json", {}) or {}
    news = collect_news(companies, settings, days, errors)
    discl, mapping = collect_dart(companies, settings, days, finance_cache, errors)
    found = {**news, **discl}

    # 이미 있는 항목은 업체 목록만 갱신
    new_list = []
    for iid, it in found.items():
        if iid in existing:
            ex = existing[iid]
            ex["company_ids"] = sorted(set(ex["company_ids"]) | set(it["company_ids"]))
        else:
            new_list.append(it)

    cutoff = (run_dt - timedelta(days=settings["dedupe"]["window_days"] + 2)).isoformat()
    recent = [it for it in existing.values() if it["published"] >= cutoff]
    kept = dedupe(new_list, recent, window_days=settings["dedupe"]["window_days"],
                  threshold=settings["dedupe"]["title_similarity"])
    enrich_types(kept, settings, names)
    for it in kept:
        it["first_seen"] = run_date
        it["company_ids"] = sorted(set(it["company_ids"]))
        existing[it["id"]] = it
    log.info("신규 %d건 (묶음 처리 전 %d건)", len(kept), len(new_list))

    months = store.save_items(existing)
    save_json(DATA_DIR / "finance.json", finance_cache)
    save_json(DATA_DIR / "dart_map.json", {names.get(k, k): v for k, v in mapping.items()})

    pub_companies = []
    for c in load_json(CONFIG_DIR / "companies.json"):
        pc = {k: v for k, v in c.items() if k not in PUBLIC_DROP}
        pc["finance"] = finance_cache.get(c["id"])
        pc["patents"] = None  # KIPRIS 연결 후 채움
        pub_companies.append(pc)
    save_json(DATA_DIR / "companies.json", pub_companies)
    save_json(DATA_DIR / "tree.json", tree)
    save_json(DATA_DIR / "settings.public.json", {"types": [{"id": t["id"], "label": t["label"]} for t in settings["types"]],
                                                   "display_default_days": settings["retention"]["display_default_days"],
                                                   "site_title": settings["site_title"]})

    site_url = os.environ.get("SITE_URL") or settings.get("site_url") or ""
    msg, body = build_telegram(run_dt, kept, {c["id"]: c for c in pub_companies}, settings, site_url)
    save_json(DATA_DIR / "briefings" / f"{run_date}.json", {"date": run_date, "text": body, "new_count": len(kept)})

    index = {
        "run_at": run_dt.isoformat(timespec="minutes"),
        "run_date": run_date,
        "new_count": len(kept),
        "total": len(existing),
        "months": months,
        "errors": errors,
        "patents_enabled": patents.available(),
        "briefing": f"briefings/{run_date}.json",
    }
    save_json(DATA_DIR / "index.json", index)

    if not args.no_telegram:
        telegram.send(msg)
    if errors:
        log.warning("일부 수집 실패 %d건: %s", len(errors), "; ".join(errors[:10]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
