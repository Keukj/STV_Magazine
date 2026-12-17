"""DART 오픈API: 고유번호 매핑, 공시 목록, 주요 재무 요약."""
from __future__ import annotations

import io
import re
import xml.etree.ElementTree as ET
import zipfile
from datetime import datetime, timedelta

from .util import KST, http_get, log, make_id

BASE = "https://opendart.fss.or.kr/api"
VIEW = "https://dart.fss.or.kr/dsaf001/main.do?rcpNo={}"


def _clean_name(n: str) -> str:
    n = re.sub(r"\(주\)|㈜|주식회사|\(.*?\)", "", n or "")
    return re.sub(r"\s+", "", n).lower()


def load_corp_codes(key: str) -> list[dict]:
    r = http_get(f"{BASE}/corpCode.xml", params={"crtfc_key": key}, timeout=120)
    z = zipfile.ZipFile(io.BytesIO(r.content))
    root = ET.fromstring(z.read(z.namelist()[0]))
    out = []
    for el in root.iter("list"):
        out.append({
            "corp_code": el.findtext("corp_code", "").strip(),
            "corp_name": el.findtext("corp_name", "").strip(),
            "stock_code": el.findtext("stock_code", "").strip(),
        })
    log.info("DART 고유번호 %d건 로드", len(out))
    return out


def map_companies(companies: list[dict], corp_list: list[dict]) -> dict[str, str]:
    """업체 id -> DART corp_code. 종목코드 우선, 없으면 정식명 정확 일치(유일할 때만)."""
    by_stock = {c["stock_code"]: c["corp_code"] for c in corp_list if c["stock_code"]}
    by_name: dict[str, list[str]] = {}
    for c in corp_list:
        by_name.setdefault(_clean_name(c["corp_name"]), []).append(c["corp_code"])
    result = {}
    for co in companies:
        if co.get("dart_corp_code"):
            result[co["id"]] = co["dart_corp_code"]
            continue
        if co.get("stock_code") and co["stock_code"] in by_stock:
            result[co["id"]] = by_stock[co["stock_code"]]
            continue
        cands = list(co.get("dart_names") or [])
        if co.get("segment") == "SCM" or co.get("nationality", "").startswith("한국"):
            cands.append(co.get("legal_name", "").split(" / ")[0])
            cands.append(co["name"])
        for nm in cands:
            cn = _clean_name(nm)
            # 두 글자 이하 일반명(예: 삼광)은 동명 법인 오매핑 위험이 커서 자동 매핑하지 않는다(설정에서 직접 지정).
            if len(cn) < 3 and nm not in (co.get("dart_names") or []):
                continue
            hits = by_name.get(cn, [])
            if len(hits) == 1:
                result[co["id"]] = hits[0]
                break
    log.info("DART 매핑 %d/%d개사", len(result), len(companies))
    return result


def disclosures(key: str, corp_code: str, days: int) -> list[dict]:
    end = datetime.now(KST)
    bgn = end - timedelta(days=days)
    r = http_get(f"{BASE}/list.json", params={
        "crtfc_key": key, "corp_code": corp_code,
        "bgn_de": bgn.strftime("%Y%m%d"), "end_de": end.strftime("%Y%m%d"), "page_count": 100,
    })
    js = r.json()
    if js.get("status") not in ("000", "013"):
        log.warning("DART list 오류 %s: %s", corp_code, js.get("message"))
        return []
    out = []
    for d in js.get("list", []) or []:
        dt = datetime.strptime(d["rcept_dt"], "%Y%m%d").replace(hour=18, tzinfo=KST)
        out.append({
            "id": make_id("dart", d["rcept_no"]),
            "kind": "disclosure",
            "type": "disclosure",
            "title": d["report_nm"].strip(),
            "title_orig": d["report_nm"].strip(),
            "lang": "ko",
            "source": "DART",
            "source_url": "https://dart.fss.or.kr",
            "link": VIEW.format(d["rcept_no"]),
            "published": dt.isoformat(timespec="minutes"),
            "filer": d.get("flr_nm", ""),
        })
    return out


_ACC = {"매출액": "revenue", "수익(매출액)": "revenue", "영업이익": "op_income", "영업이익(손실)": "op_income",
        "당기순이익": "net_income", "당기순이익(손실)": "net_income", "자산총계": "assets", "부채총계": "liabilities",
        "자본총계": "equity"}


def _num(s: str):
    s = (s or "").replace(",", "").strip()
    if not s or s == "-":
        return None
    try:
        return int(s)
    except ValueError:
        return None


def finance(key: str, corp_code: str, year: int) -> dict | None:
    """사업보고서 주요계정(연결 우선). 상장사·XBRL 제출사만 제공된다."""
    r = http_get(f"{BASE}/fnlttSinglAcnt.json", params={
        "crtfc_key": key, "corp_code": corp_code, "bsns_year": str(year), "reprt_code": "11011"})
    js = r.json()
    if js.get("status") != "000":
        return None
    rows = js.get("list", [])
    best: dict[str, dict] = {}
    for fs in ("CFS", "OFS"):
        for row in rows:
            if row.get("fs_div") != fs:
                continue
            k = _ACC.get(row.get("account_nm", "").strip())
            if k and k not in best:
                best[k] = {"cur": _num(row.get("thstrm_amount")), "prev": _num(row.get("frmtrm_amount")),
                           "prev2": _num(row.get("bfefrmtrm_amount")), "fs": fs}
        if best:
            break
    if not best:
        return None
    return {"year": year, "unit": "KRW", "accounts": best, "source": "DART 사업보고서 주요계정"}
