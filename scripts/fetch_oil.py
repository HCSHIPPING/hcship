#!/usr/bin/env python3
"""오피넷(한국석유공사) 국제유가에서 Dubai·Brent·WTI 일간 가격($/bbl)을 수집해
사이트 비밀번호로 암호화한 data/oil.enc.js 로 저장합니다.

- 기간: 오늘 기준 OIL_DAYS(기본 10)일 전 ~ 오늘 (전일 대비 계산을 위해 며칠 앞부터 조회)
- Dubai(현물, 싱가포르 거래 추정값), Brent(ICE 선물), WTI(NYMEX 선물)
- 오피넷은 T일 가격을 T+1일(화~토)에 올립니다. 가격이 0으로 나온 날(현지 휴장)은 빈 값으로 둡니다.

GitHub Actions에서 5분마다 실행됩니다. 필요 패키지: cryptography
  SITE_PASSWORD=... python scripts/fetch_oil.py
  python scripts/fetch_oil.py --dry      (암호화·저장 없이 결과만 출력)

사이트: https://www.opinet.co.kr/glopcoilSelect.do (국제유가 → 원유)
"""
import html
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_bptc import KST, encrypt  # noqa: E402  (같은 암호화 형식 사용)

URL = "https://www.opinet.co.kr/glopcoilSelect.do"
DAYS = int(os.environ.get("OIL_DAYS", "10"))
DRY = "--dry" in sys.argv
UA = "Mozilla/5.0 (oil-price-dashboard)"
KEYS = ["dubai", "brent", "wti"]                 # 결과 표의 가격 칸 순서


def post(form, tries=5):
    data = urllib.parse.urlencode(form).encode("ascii")
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(URL, data=data, method="POST", headers={
                "User-Agent": UA, "Content-Type": "application/x-www-form-urlencoded",
                "Referer": URL,
            })
            with urllib.request.urlopen(req, timeout=30) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            if "tbody2" in body:
                return body
            last = RuntimeError("결과 표가 없는 응답")
        except Exception as e:  # noqa: BLE001  (연결 끊김·타임아웃 → 다시 시도)
            last = e
        time.sleep(min(2 + i * 3, 10))
    raise RuntimeError(f"오피넷 조회 실패 ({tries}회 시도): {last}")


def num(s):
    s = (s or "").replace(",", "").strip()
    try:
        v = float(s)
    except ValueError:
        return None
    return v if v > 0 else None                  # 0 = 해당 시장 휴장 등으로 가격 없음


def fetch(start, end):
    page = post({
        "TERM": "D",
        "STA_Y": f"{start:%Y}", "STA_M": f"{start:%m}", "STA_D": f"{start:%d}",
        "END_Y": f"{end:%Y}", "END_M": f"{end:%m}", "END_D": f"{end:%d}",
        "OILSRTCD1": "001", "OILSRTCD2": "002", "OILSRTCD3": "003", "SEL_DIV": "div_dar",
    })
    m = re.search(r'<tbody[^>]*id="tbody2"[^>]*>(.*?)</tbody>', page, re.S | re.I)   # tbody2 = $/bbl
    if not m:
        raise RuntimeError("달러 가격 표(tbody2)를 찾지 못했습니다. 사이트 구조가 바뀌었을 수 있습니다.")
    days = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S | re.I):
        cells = [re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]*>?", " ", "<td" + c)))
                 for c in re.split(r"<td", tr, flags=re.I)[1:]]
        dm = re.match(r"(\d{2})년(\d{1,2})월(\d{1,2})일", cells[0]) if cells else None
        if not dm or len(cells) < 1 + len(KEYS):
            continue
        d = {"date": f"20{dm.group(1)}-{int(dm.group(2)):02d}-{int(dm.group(3)):02d}"}
        d.update({k: num(v) for k, v in zip(KEYS, cells[1:])})
        days.append(d)
    if not days:
        raise RuntimeError("국제유가 표에 자료가 없습니다.")
    days.sort(key=lambda d: d["date"])
    return days


def main():
    password = os.environ.get("SITE_PASSWORD", "")
    if not password and not DRY:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다. (GitHub → Settings → Secrets and variables → Actions)")
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS)).date()
    days = fetch(start - timedelta(days=10), now.date())   # 첫날 전일 대비용으로 앞쪽 여유분 포함

    last = {}                                    # 유종별 직전 가격 (휴장일은 건너뛰고 비교)
    for d in days:
        for k in KEYS:
            v = d[k]
            d[k + "_chg"] = round(v - last[k], 2) if v is not None and k in last else None
            if v is not None:
                last[k] = v
    days = [d for d in days if d["date"] >= f"{start:%Y-%m-%d}"]

    payload = {
        "source": "Opinet (KNOC) international crude prices",
        "unit": "USD/bbl",
        "series": {"dubai": "Dubai (현물)", "brent": "Brent (ICE 선물)", "wti": "WTI (NYMEX 선물)"},
        "period": {"from": start.isoformat(), "to": now.date().isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "days": days,
    }
    if DRY:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "oil.enc.js").write_text("window.OIL_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    lt = days[-1] if days else {}
    print(f"OIL: {len(days)}일 저장 ({start} ~ {now.date()}), 최근 {lt.get('date')} "
          f"Dubai {lt.get('dubai')} / Brent {lt.get('brent')} / WTI {lt.get('wti')}")


if __name__ == "__main__":
    main()
