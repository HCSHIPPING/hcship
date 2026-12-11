#!/usr/bin/env python3
"""BPTC(신선대·감만) 선석배정 현황에서 선사코드(기본 SKR) 모선을 수집해 data/ 에 저장.

표준 라이브러리만 사용합니다. GitHub Actions에서 주기적으로 실행됩니다.
  python scripts/fetch_bptc.py            # SKR
  OPER_CD=SKR DAYS_BACK=7 DAYS_AHEAD=30 python scripts/fetch_bptc.py
"""
import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

URL = "https://info.bptc.co.kr/Berth_status_text_servlet_sw_kr"
REFERER = "https://info.bptc.co.kr/content/sw/frame/berth_status_text_frame_sw_kr.jsp?p_id=BETX_SH_KR&snb_num=2&snb_div=service"
KST = timezone(timedelta(hours=9))

OPER_CD = os.environ.get("OPER_CD", "SKR").strip().upper()
DAYS_BACK = int(os.environ.get("DAYS_BACK", "7"))
DAYS_AHEAD = int(os.environ.get("DAYS_AHEAD", "30"))

# 결과 테이블 컬럼 순서 (BPTC 화면 기준)
COLUMNS = [
    "terminal",     # 구분 (신선대/감만)
    "berth",        # 선석
    "voyage",       # 모선항차
    "vessel",       # 선박명
    "side",         # 접안 (S/P)
    "operator",     # 선사
    "eta",          # 입항 예정일시
    "ata",          # 입항일시
    "work_done",    # 작업완료일시
    "etd",          # 출항일시
    "cargo_close",  # 반입 마감일시
    "discharge",    # 양하
    "load",         # 선적
    "shifting",     # S/H
    "transship",    # 전배
    "route",        # 항로
    "quarantine",   # 검역
]
NUMERIC = {"discharge", "load", "shifting", "transship"}
TIME = {"eta", "ata", "work_done", "etd", "cargo_close"}


def fetch(start, end):
    form = {
        "v_time": "term",
        "YEAR1": f"{start:%Y}", "MONTH1": f"{start:%m}", "DAY1": f"{start:%d}",
        "YEAR2": f"{end:%Y}", "MONTH2": f"{end:%m}", "DAY2": f"{end:%d}",
        "ROCD": "ALL",
        "v_oper_cd": OPER_CD,
        "ORDER": "item2",
        "v_gu": "A",
    }
    req = urllib.request.Request(
        URL,
        data=urllib.parse.urlencode(form).encode("ascii"),
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "Referer": REFERER,
            "User-Agent": "Mozilla/5.0 (berth-status-dashboard)",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("euc-kr", errors="replace")


def to_iso(s):
    s = s.strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y/%m/%d %H:%M").replace(tzinfo=KST).isoformat()
    except ValueError:
        return None


def parse(page):
    m = re.search(r"<tbody>(.*?)</tbody>", page, re.S | re.I)
    if not m:
        raise RuntimeError("결과 테이블(tbody)을 찾지 못했습니다. 사이트 구조가 바뀌었을 수 있습니다.")
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S | re.I):
        cells = [html.unescape(re.sub(r"<[^>]+>", "", c)).strip()
                 for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if len(cells) < len(COLUMNS):
            continue
        rec = {}
        for key, val in zip(COLUMNS, cells):
            if key in NUMERIC:
                rec[key] = int(val) if val.isdigit() else 0
            elif key in TIME:
                rec[key] = to_iso(val)
            else:
                rec[key] = val
        rows.append(rec)
    return rows


MAIN_URL = "https://info.bptc.co.kr/content/index.jsp"


def fetch_main():
    req = urllib.request.Request(MAIN_URL, headers={"User-Agent": "Mozilla/5.0 (berth-status-dashboard)"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        return resp.read().decode("euc-kr", errors="replace")


def voyage_key(v):
    """'SWMM-4' 와 'SWMM-2026-4' 를 같은 키 'SWMM-4' 로 맞춤."""
    parts = (v or "").strip().split("-")
    return f"{parts[0]}-{parts[-1]}" if len(parts) >= 2 else (v or "").strip()


def counts(s):
    m = re.match(r"\s*(\d+)\s*/\s*(\d+)\s*/\s*(\d+)", s)
    return {"total": int(m.group(1)), "done": int(m.group(2)), "remain": int(m.group(3))} if m else None


def parse_work(page):
    """메인 페이지 '본선작업현황'(작업 중인 모든 선박의 작업률)을 파싱."""
    out = []
    for sec in re.finditer(r'<dt><button type="button"><span>([^<]+)</span></button></dt>(.*?)</dl>', page, re.S):
        terminal = sec.group(1).strip()
        for li in re.findall(r'<li class="ship-li">(.*?)</li>', sec.group(2), re.S):
            berth = re.search(r"No\.(\d+)", li)
            prog = re.search(r'class="progress[^"]*">\s*(\d+)\s*<span>%', li)
            title = re.search(r'class="title">\s*([^<]+?)\s*<', li)
            name = re.search(r">([^<]*?)\(([A-Z0-9]{2,5})\)</a>", li)
            times = re.findall(r'shiptime">.*?<span>([^<]*)</span>', li, re.S)
            ops = re.search(r'class="txt2-wr operator">(.*?)</div>', li, re.S)
            spans = re.findall(r"<span>([^<]*)</span>", ops.group(1)) if ops else []
            if not (title and name):
                continue
            out.append({
                "terminal": terminal,
                "berth": berth.group(1) if berth else "",
                "voyage": title.group(1),
                "vessel": html.unescape(name.group(1)).strip(),
                "operator": name.group(2),
                "progress": int(prog.group(1)) if prog else None,
                "eta": to_iso(times[0]) if len(times) > 0 else None,
                "etd": to_iso(times[1]) if len(times) > 1 else None,
                "discharge": counts(spans[0]) if len(spans) > 0 else None,
                "load": counts(spans[1]) if len(spans) > 1 else None,
            })
    return out


def main():
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS_BACK)).date()
    end = (now + timedelta(days=DAYS_AHEAD)).date()
    page = fetch(start, end)
    calls = parse(page)
    m = re.search(r"(\d+)개의 자료", page)
    if m and int(m.group(1)) != len(calls):
        print(f"경고: 사이트 표기 {m.group(1)}건, 파싱 {len(calls)}건", file=sys.stderr)

    # 본선 작업률 (메인 페이지) — 실패해도 스케줄은 저장
    work = []
    try:
        work = [w for w in parse_work(fetch_main()) if w["operator"] == OPER_CD]
    except Exception as e:  # noqa: BLE001
        print(f"경고: 본선작업현황 수집 실패: {e}", file=sys.stderr)
    by_key = {voyage_key(w["voyage"]): w for w in work}
    for c in calls:
        w = by_key.get(voyage_key(c["voyage"]))
        c["work"] = {k: w[k] for k in ("progress", "discharge", "load")} if w else None

    payload = {
        "source": "BPTC berth status (T)",
        "operator": OPER_CD,
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "count": len(calls),
        "calls": calls,
        "work": work,  # 현재 작업 중인 SKR 선박 (매칭 안 된 경우 대비 원본도 보관)
    }
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    (out / "skr.json").write_text(text, encoding="utf-8")
    # file:// 에서도 열리도록 JS 버전도 함께 저장
    (out / "skr.js").write_text("window.BERTH_DATA = " + text + ";\n", encoding="utf-8")
    print(f"{OPER_CD}: {len(calls)}건 저장 ({start} ~ {end}), 작업중 {len(work)}척")


if __name__ == "__main__":
    main()
