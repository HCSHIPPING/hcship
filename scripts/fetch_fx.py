#!/usr/bin/env python3
"""하나은행 고시환율에서 USD 환율을 수집해 사이트 비밀번호로 암호화한 data/fx.enc.js 로 저장합니다.

- 일자별: 오늘 기준 FX_DAYS(기본 10)일 전 ~ 오늘, 하나은행 '기간환율변동'(최초 고시회차) 일자별 환율
- 오늘 현재: '일중환율변동'의 최신 고시회차 환율

GitHub Actions에서 5분마다 실행됩니다. 필요 패키지: cryptography
  SITE_PASSWORD=... python scripts/fetch_fx.py
  python scripts/fetch_fx.py --dry      (암호화·저장 없이 결과만 출력)

사이트: https://www.kebhana.com/cont/mall/mall15/mall1501/index.jsp (환율조회)
하나은행 서버가 연결을 자주 끊어서 요청마다 여러 번 다시 시도합니다.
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

BASE = "https://www.kebhana.com/cms/rate/"
CUR = os.environ.get("FX_CUR", "USD").strip().upper()
DAYS = int(os.environ.get("FX_DAYS", "10"))
DRY = "--dry" in sys.argv
UA = "Mozilla/5.0 (fx-rate-dashboard)"

# 결과 표의 숫자 칸 순서 (일자 또는 회차·시간 다음)
FIELDS = ["cash_buy", "cash_sell", "send", "receive", "check_sell", "base", "change", "fee_rate", "usd_rate"]


def post(path, form, tries=8):
    data = urllib.parse.urlencode(form).encode("ascii")
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(BASE + path, data=data, method="POST", headers={
                "User-Agent": UA, "X-Requested-With": "XMLHttpRequest",
                "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                "Referer": "https://www.kebhana.com/cms/rate/index.do?contentUrl=/cms/rate/wpfxd651_07i.do",
            })
            with urllib.request.urlopen(req, timeout=20) as resp:
                body = resp.read().decode("utf-8", errors="replace")
            if body.strip():
                return body
            last = RuntimeError("빈 응답")
        except Exception as e:  # noqa: BLE001  (연결 끊김·타임아웃 → 다시 시도)
            last = e
        time.sleep(min(2 + i * 2, 10))
    raise RuntimeError(f"{path} 조회 실패 ({tries}회 시도): {last}")


def num(s):
    s = (s or "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def rows(page):
    m = re.search(r"<tbody[^>]*>(.*?)</tbody>", page, re.S | re.I)
    if not m:
        raise RuntimeError("결과 표(tbody)를 찾지 못했습니다. 사이트 구조가 바뀌었을 수 있습니다.")
    out = []
    for tr in re.findall(r"<tr[^>]*>(.*?)</tr>", m.group(1), re.S | re.I):
        # 첫 칸(일자)에 </td> 가 빠진 경우가 있어 <td 기준으로 나눔
        cells = [re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>?", " ", "<td" + c))).strip()
                 for c in re.split(r"<td", tr, flags=re.I)[1:]]
        if cells:
            out.append(cells)
    return out


def daily(start, end):
    """기간환율변동: 일자별 최초 고시 환율 (최근 날짜가 먼저)."""
    q = start - timedelta(days=7)                # 첫날의 전일 대비를 계산하려고 며칠 앞부터 조회
    page = post("wpfxd651_07i_02.do", {
        "ajax": "true", "curCd": CUR, "inqType": "3", "tmpPbldDvCd": "1", "pbldDvCd": "1", "inqKindCd": "1",
        "tmpInqStrDt_p": f"{q:%Y-%m-%d}", "tmpInqEndDt_p": f"{end:%Y-%m-%d}",
        "inqStrDt": f"{q:%Y%m%d}", "inqEndDt": f"{end:%Y%m%d}", "requestTarget": "searchContentDiv",
    })
    days = []
    for c in rows(page):
        if len(c) < 1 + len(FIELDS) or not re.match(r"\d{4}-\d{2}-\d{2}$", c[0]):
            continue
        d = {"date": c[0]}
        d.update({k: num(v) for k, v in zip(FIELDS, c[1:])})
        days.append(d)
    if not days:
        raise RuntimeError("기간 환율 표에 자료가 없습니다.")
    days.sort(key=lambda d: d["date"])
    for prev, d in zip(days, days[1:]):          # 전일 대비는 직접 계산 (사이트 표는 부호가 그림으로만 표시됨)
        d["change"] = round(d["base"] - prev["base"], 2) if d["base"] and prev["base"] else None
    days[0]["change"] = None
    return [d for d in days if d["date"] >= f"{start:%Y-%m-%d}"]


def latest(today):
    """일중환율변동: 오늘 최신 고시회차 환율."""
    page = post("wpfxd651_07i_01.do", {
        "ajax": "true", "curCd": CUR, "inqType": "0", "tmpPbldDvCd": "1",
        "tmpInqStrDt_d": f"{today:%Y-%m-%d}", "inqDt": f"{today:%Y%m%d}", "inqDvCd": "1",
        "requestTarget": "searchContentDiv",
    })
    for c in rows(page):
        if len(c) >= 2 + len(FIELDS) and c[0].isdigit() and re.match(r"\d{2}:\d{2}", c[1]):
            r = {"round": int(c[0]), "time": c[1]}
            r.update({k: num(v) for k, v in zip(FIELDS, c[2:])})
            m = re.search(r"기준일\s*:\s*(\d{4})년\s*(\d{1,2})월\s*(\d{1,2})일", re.sub(r"<[^>]+>", " ", page))
            r["date"] = f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else f"{today:%Y-%m-%d}"
            return r                                # 표 맨 위가 최신 회차
    return None


def main():
    password = os.environ.get("SITE_PASSWORD", "")
    if not password and not DRY:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다. (GitHub → Settings → Secrets and variables → Actions)")
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS)).date()
    days = daily(start, now.date())
    cur = None
    try:
        cur = latest(now.date())
    except Exception as e:  # noqa: BLE001  (현재 회차를 못 받아도 일자별 표는 저장)
        print(f"경고: 오늘 최신 회차 조회 실패: {e}", file=sys.stderr)

    payload = {
        "source": "KEB Hana Bank posted rates",
        "currency": CUR,
        "basis": "최초 고시회차",
        "period": {"from": start.isoformat(), "to": now.date().isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "days": days,
        "latest": cur,
    }
    if DRY:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "fx.enc.js").write_text("window.FX_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    lt = f", 최신 {cur['round']}회차 {cur['time']} 매매기준율 {cur['base']}" if cur else ""
    print(f"FX {CUR}: {len(days)}일 저장 ({start} ~ {now.date()}){lt}")


if __name__ == "__main__":
    main()
