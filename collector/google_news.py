"""구글 뉴스 RSS 수집.

저작권 원칙: 기사 제목, 매체명, 날짜, 원문 링크만 저장한다(본문 복제 없음).
구글 뉴스 RSS는 기사 발췌문을 제공하지 않는다.
"""
from __future__ import annotations

import html
import re
import xml.etree.ElementTree as ET
from datetime import timezone
from email.utils import parsedate_to_datetime
from urllib.parse import quote

from .util import http_get, log, make_id, to_kst_iso

RSS = "https://news.google.com/rss/search?q={q}&hl={hl}&gl={gl}&ceid={ceid}"


def _quote_term(t: str) -> str:
    t = t.strip().replace('"', "")
    return f'"{t}"'


def build_query(company: dict, days: int, suffix: str = "", use_require: bool = True) -> str:
    """use_require=False: 외국어 판(베트남어·중국어 등)에서는 한국어 동반어를 쓰지 않는다."""
    kw = company["keywords"]
    names = kw.get("queries") or [company["name"]]
    q = " OR ".join(_quote_term(n) for n in names)
    if len(names) > 1:
        q = f"({q})"
    req = (kw.get("require") or []) if use_require else []
    if req:
        q += " (" + " OR ".join(_quote_term(r) if " " in r else r for r in req) + ")"
    if suffix:
        q += " " + suffix
    for ex in kw.get("exclude") or []:
        q += " -" + _quote_term(ex)
    q += f" when:{days}d"
    return q


_src_suffix = re.compile(r"\s+-\s+[^-]{1,60}$")


def fetch(query: str, edition: dict, lang: str, max_items: int = 40) -> list[dict] | None:
    """실패하면 None (호출 측에서 오류로 기록)."""
    url = RSS.format(q=quote(query), hl=edition["hl"], gl=edition["gl"], ceid=quote(edition["ceid"]))
    try:
        r = http_get(url, timeout=30)
        root = ET.fromstring(r.content)
    except Exception as e:  # noqa: BLE001
        log.warning("RSS 실패 [%s] %s: %s", lang, query, e)
        return None
    out = []
    for it in root.iter("item"):
        title = html.unescape((it.findtext("title") or "").strip())
        link = (it.findtext("link") or "").strip()
        src_el = it.find("source")
        source = (src_el.text or "").strip() if src_el is not None else ""
        source_url = src_el.get("url", "") if src_el is not None else ""
        if source and title.endswith(" - " + source):
            title = title[: -len(" - " + source)]
        else:
            title = _src_suffix.sub("", title) if source else title
        try:
            pub = parsedate_to_datetime(it.findtext("pubDate") or "")
            if pub.tzinfo is None:
                pub = pub.replace(tzinfo=timezone.utc)
        except Exception:  # noqa: BLE001
            continue
        if not title or not link:
            continue
        out.append({
            "id": make_id("news", source, title),
            "kind": "news",
            "title": title,
            "title_orig": title,
            "lang": lang,
            "source": source,
            "source_url": source_url,
            "link": link,
            "published": to_kst_iso(pub),
        })
        if len(out) >= max_items:
            break
    return out


# 상장사 시황 기사에 흔한 말: 이름이 일반명사와 겹치는 업체도 이런 말이 제목에 있으면 회사 기사로 본다
MARKET_WORDS = ["특징주", "주가", "급등", "급락", "상승", "하락", "순매수", "순매도", "상한가", "하한가", "공시",
                "실적", "영업이익", "매출", "수주", "목표주가", "코스닥", "코스피", "자사주", "투자", "공급"]


def _has(title_l: str, term: str) -> bool:
    t = term.lower().strip()
    if not t:
        return False
    if t.isascii():  # 영문은 단어 단위로 (UIL이 build에 걸리지 않게)
        return re.search(r"(?<![a-z0-9])" + re.escape(t) + r"(?![a-z0-9])", title_l) is not None
    return t in title_l


def relevant(item: dict, company: dict) -> bool:
    """동명 회사·본문 언급 기사 걸러내기.

    1) 제목에 회사명(검색어 중 하나)이 있어야 한다. 구글 뉴스는 본문까지 검색하므로 업종 나열 기사가 많이 섞인다.
    2) 제외어가 제목에 있으면 탈락.
    3) 이름이 흔한 업체(필수 동반어가 지정된 업체)는 동반어나 시황 용어가 제목에 함께 있어야 한다.
    """
    kw = company["keywords"]
    title_l = item.get("title_orig", item["title"]).lower()
    names = kw.get("queries") or [company["name"]]
    if not any(_has(title_l, n) for n in names):
        return False
    for ex in kw.get("exclude") or []:
        if ex.lower() in title_l:
            return False
    req = kw.get("require") or []
    if req:
        words = req + (MARKET_WORDS if item.get("lang") == "ko" else [])
        if not any(_has(title_l, w) for w in words):
            return False
    return True
