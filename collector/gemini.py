"""Google AI Studio(Gemini) API: 외국어 제목 번역, 유형 판정 보조, 아침 브리핑 요약.

키가 없거나 호출이 실패하면 None을 돌려주고, 호출하는 쪽에서 규칙 기반으로 대체한다.
"""
from __future__ import annotations

import json
import os
import re

from .util import http_post_json, log

API = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"


def _model() -> str:
    # 'gemini-flash-latest'는 구글이 최신 Flash 모델로 자동 연결하는 별칭(무료 등급 사용 가능)
    return os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"


def available() -> bool:
    return bool(os.environ.get("GEMINI_API_KEY"))


def generate(prompt: str, *, as_json: bool = False, temperature: float = 0.2) -> str | None:
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        return None
    body = {
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temperature},
    }
    if as_json:
        body["generationConfig"]["responseMimeType"] = "application/json"
    try:
        js = http_post_json(API.format(model=_model()), body, headers={"x-goog-api-key": key}, timeout=90)
        parts = js["candidates"][0]["content"]["parts"]
        return "".join(p.get("text", "") for p in parts).strip()
    except Exception as e:  # noqa: BLE001
        log.warning("Gemini 호출 실패: %s", e)
        return None


def _parse_json(text: str):
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        m = re.search(r"\[.*\]|\{.*\}", text, re.S)
        if m:
            try:
                return json.loads(m.group(0))
            except json.JSONDecodeError:
                return None
    return None


TYPE_IDS = ["earnings", "order", "invest", "report", "patent", "people"]


def translate_and_classify(items: list[dict]) -> dict[str, dict]:
    """[{id,title,lang,company}] -> {id: {"ko": 번역제목, "type": 유형}}. 40건씩 묶어 호출."""
    out: dict[str, dict] = {}
    for i in range(0, len(items), 40):
        chunk = items[i:i + 40]
        lines = [{"id": it["id"], "lang": it["lang"], "company": it["company"], "title": it["title"]} for it in chunk]
        prompt = (
            "너는 한국 전자부품 업계 뉴스 편집자다. 아래 JSON 배열의 각 기사 제목에 대해 다음을 판단해 JSON 배열로만 답하라.\n"
            "- ko: 한국어 제목. lang이 ko면 원문 그대로, 아니면 자연스러운 한국어로 번역(회사명은 원어 유지 가능).\n"
            "- type: 다음 중 하나. earnings(실적), order(수주·공급계약), invest(증설·투자·공장·M&A), "
            "report(증권사 리포트·목표주가), patent(특허 출원·등록·소송), people(인사·주가 시황·기타).\n"
            "추측으로 내용을 더하지 말고 제목에 있는 정보만 사용하라.\n"
            '출력 형식: [{"id":"...","ko":"...","type":"..."}]\n\n'
            + json.dumps(lines, ensure_ascii=False)
        )
        data = _parse_json(generate(prompt, as_json=True))
        if not isinstance(data, list):
            continue
        for d in data:
            if isinstance(d, dict) and d.get("id"):
                t = d.get("type") if d.get("type") in TYPE_IDS else None
                out[d["id"]] = {"ko": (d.get("ko") or "").strip(), "type": t}
    return out


def briefing(date_label: str, scm_items: list[dict], comp_items: list[dict]) -> str | None:
    """텔레그램 아침 브리핑 본문(평문). 제목 목록만 근거로 요약한다."""
    def fmt(items):
        return "\n".join(f"- [{it['type_label']}] {it['companies']}: {it['title']} ({it['source']})" for it in items[:60]) or "- (없음)"

    prompt = (
        f"너는 대현에스티(산업용 보호필름·테이프 제조사) 영업팀을 위한 아침 브리핑 작성자다. 날짜: {date_label}.\n"
        "아래는 오늘 새로 수집된 뉴스·공시 제목 목록이다. 제목에 있는 사실만 근거로, 과장이나 추측 없이 한국어로 작성하라.\n"
        "형식:\n"
        "1) 'SCM 동향' 단락: 핵심 3~5줄 (실적·수주·증설 우선, 업체명 명시)\n"
        "2) '경쟁사 동향' 단락: 핵심 1~3줄 (없으면 '특이 소식 없음')\n"
        "3) '영업 참고' 1줄: 대현에스티 원단 영업에 의미 있어 보이는 점 (없으면 생략)\n"
        "각 줄은 '• '로 시작. 마크다운 기호(*, #)는 쓰지 마라. 전체 900자 이내.\n\n"
        f"[SCM 업체 소식]\n{fmt(scm_items)}\n\n[경쟁사 소식]\n{fmt(comp_items)}"
    )
    return generate(prompt, temperature=0.3)
