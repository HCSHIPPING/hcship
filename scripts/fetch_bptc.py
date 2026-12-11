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


def main():
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS_BACK)).date()
    end = (now + timedelta(days=DAYS_AHEAD)).date()
    page = fetch(start, end)
    calls = parse(page)
    m = re.search(r"(\d+)개의 자료", page)
    if m and int(m.group(1)) != len(calls):
        print(f"경고: 사이트 표기 {m.group(1)}건, 파싱 {len(calls)}건", file=sys.stderr)

    payload = {
        "source": "BPTC berth status (T)",
        "operator": OPER_CD,
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "count": len(calls),
        "calls": calls,
    }
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    text = json.dumps(payload, ensure_ascii=False, indent=1)
    (out / "skr.json").write_text(text, encoding="utf-8")
    # file:// 에서도 열리도록 JS 버전도 함께 저장
    (out / "skr.js").write_text("window.BERTH_DATA = " + text + ";\n", encoding="utf-8")
    print(f"{OPER_CD}: {len(calls)}건 저장 ({start} ~ {end})")


if __name__ == "__main__":
    main()
