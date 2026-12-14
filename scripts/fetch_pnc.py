#!/usr/bin/env python3
"""PNC(부산신항만) 정보조회서비스의 선석배정현황(T) 목록에서 선사코드 SKR·HAS(시노코·흥아) 모선을 수집해
사이트 비밀번호로 암호화한 data/pnc.enc.js 로 저장합니다. (평문 데이터는 저장하지 않음)

GitHub Actions에서 주기적으로 실행됩니다. 필요 패키지: cryptography
  SITE_PASSWORD=... python scripts/fetch_pnc.py
  PNC_OPER_CD=SKR,HAS DAYS_BACK=7 DAYS_AHEAD=30 SITE_PASSWORD=... python scripts/fetch_pnc.py
  python scripts/fetch_pnc.py --dry     (암호화·저장 없이 수집 결과만 출력)

사이트: https://svc.pncport.com/info/CMS/Ship/Info.pnc?mCode=MN014
암호화 형식은 scripts/fetch_bptc.py 와 같습니다.
"""
import html
import http.cookiejar
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_bptc import KST, encrypt  # noqa: E402  (같은 암호화 형식 사용)

URL = "https://svc.pncport.com/info/CMS/Ship/Info.pnc?mCode=MN014"
OPERS = [s.strip().upper() for s in os.environ.get("PNC_OPER_CD", "SKR,HAS").split(",") if s.strip()]
DAYS_BACK = int(os.environ.get("DAYS_BACK", "7"))
DAYS_AHEAD = int(os.environ.get("DAYS_AHEAD", "30"))
UA = "Mozilla/5.0 (berth-status-dashboard)"
DRY = "--dry" in sys.argv

_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

# 목록 표의 칸 순서 (PNC 화면 기준)
COLUMNS = ["no", "vessel", "vsl_code", "line_voyage", "operator", "route", "side",
           "berth_time", "etd", "berth", "cargo_close", "discharge", "load", "shifting",
           "lineman", "docs", "updated"]


def fetch(start, end, oper, rowcount):
    form = {"STARTDATE": f"{start:%Y%m%d}", "ENDDATE": f"{end:%Y%m%d}",
            "ROUTE": "", "OPERATOR": oper, "ROWCOUNT": rowcount}
    req = urllib.request.Request(
        URL, data=urllib.parse.urlencode(form).encode("utf-8"),
        headers={"Content-Type": "application/x-www-form-urlencoded", "User-Agent": UA, "Referer": URL},
        method="POST",
    )
    with _opener.open(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def rowcount_options(page):
    m = re.search(r'<select[^>]*name="ROWCOUNT"[^>]*>(.*?)</select>', page, re.S | re.I)
    vals = re.findall(r'<option[^>]*value="(\d+)"', m.group(1)) if m else []
    return max(vals, key=int) if vals else "100"


def text(cell):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", cell))).strip()


def to_iso(s):
    m = re.search(r"(\d{4}-\d{2}-\d{2} \d{2}:\d{2})", s or "")
    return datetime.strptime(m.group(1), "%Y-%m-%d %H:%M").replace(tzinfo=KST) if m else None


def num(s):
    m = re.search(r"-?\d[\d,]*", s or "")
    return int(m.group(0).replace(",", "")) if m else 0


def parse(page):
    m = re.search(r"<tbody[^>]*>(.*?)</tbody>", page, re.S | re.I)
    if not m:
        raise RuntimeError("결과 표(tbody)를 찾지 못했습니다. 사이트 구조가 바뀌었을 수 있습니다.")
    rows = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S | re.I):
        cells = [text(c) for c in re.findall(r"<td[^>]*>(.*?)</td>", tr, re.S | re.I)]
        if len(cells) < 14 or not cells[1]:
            continue
        rows.append(dict(zip(COLUMNS, cells)))
    return rows


def convert(r, now):
    berth_t, etd = to_iso(r["berth_time"]), to_iso(r["etd"])
    code = r["vsl_code"].split("/")[0].strip()          # 'MESS-003/2026' → 'MESS-003'
    vin, _, vout = r["line_voyage"].partition("/")
    berth = re.search(r"\d+", r["berth"])
    arrived = bool(berth_t and berth_t <= now)           # 목록에는 실제/예정 구분이 없어 현재 시각으로 판단
    return {
        "terminal": "PNC",
        "berth": berth.group(0) if berth else r["berth"],
        "voyage": code,
        "vessel": r["vessel"],
        "side": {"PORT": "P", "STBD": "S", "STARBOARD": "S"}.get(r["side"].strip().upper(), r["side"]),
        "operator": r["operator"].strip(),
        "eta": None if arrived else (berth_t.isoformat() if berth_t else None),
        "ata": berth_t.isoformat() if arrived else None,
        "work_done": None,
        "etd": etd.isoformat() if etd else None,
        "cargo_close": (to_iso(r["cargo_close"]) or None) and to_iso(r["cargo_close"]).isoformat(),
        "discharge": num(r["discharge"]),
        "load": num(r["load"]),
        "shifting": num(r["shifting"]),
        "transship": 0,
        "route": r["route"].strip(),
        "quarantine": "",
        "voyage_in": vin.strip(),
        "voyage_out": (vout or vin).strip(),
        "agent": r.get("lineman", ""),
        "work": None,
    }


def main():
    password = os.environ.get("SITE_PASSWORD", "")
    if not password and not DRY:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다. (GitHub → Settings → Secrets and variables → Actions)")
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS_BACK)).date()
    end = (now + timedelta(days=DAYS_AHEAD)).date()

    # 한 번에 가장 많이 보이도록 ROWCOUNT 선택지 중 최댓값 사용
    first = fetch(start, end, OPERS[0], "100")
    rc = rowcount_options(first)
    if DRY:   # 진단: 선사 조건 없이 전체 조회 결과와 비교
        allrows = parse(fetch(start, end, "", rc))
        from collections import Counter
        print(f"[전체] 표 {len(allrows)}행, 운항선사별 {dict(Counter(r['operator'].strip() for r in allrows))}")
        print("[전체] 첫 행:", allrows[0] if allrows else None)
    calls, seen = [], set()
    for oper in OPERS:
        page = first if (oper == OPERS[0] and rc == "100") else fetch(start, end, oper, rc)
        rows = parse(page)
        if DRY:
            print(f"[{oper}] ROWCOUNT={rc} 표 {len(rows)}행, 운항선사 {sorted({r['operator'].strip() for r in rows})}")
        for r in rows:
            if r["operator"].strip().upper() != oper:   # 조회 조건이 무시되는 경우 대비
                continue
            c = convert(r, now)
            key = (c["voyage"], c["voyage_in"])
            if key not in seen:
                seen.add(key)
                calls.append(c)
    calls.sort(key=lambda c: c["ata"] or c["eta"] or "")

    payload = {
        "source": "PNC berth status (T)",
        "operator": "/".join(OPERS),
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "count": len(calls),
        "calls": calls,
    }
    working = sum(1 for c in calls if c["ata"] and not (c["etd"] and c["etd"] <= now.isoformat()))
    if DRY:
        for c in calls:
            print(c["operator"], c["vessel"], c["voyage"], c["berth"], c["ata"] or c["eta"], c["etd"], c["route"])
        print(f"PNC {'/'.join(OPERS)}: {len(calls)}건 (저장 안 함)")
        return
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "pnc.enc.js").write_text("window.PNC_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    print(f"PNC {'/'.join(OPERS)}: {len(calls)}건 저장 ({start} ~ {end}), 접안중 {working}척")


if __name__ == "__main__":
    main()
