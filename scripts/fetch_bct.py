#!/usr/bin/env python3
"""BCT(부산컨테이너터미널) 정보서비스의 선석 배정현황(목록)에서 선사코드 SKR·HAS(시노코·흥아) 모선을 수집해
사이트 비밀번호로 암호화한 data/bct.enc.js 로 저장합니다. (평문 데이터는 저장하지 않음)

작업 중인 모선은 '본선 작업 현황'의 QC별 완료·잔여량을 합쳐 작업률(%)도 함께 넣습니다.
GitHub Actions에서 주기적으로 실행됩니다. 필요 패키지: cryptography
  SITE_PASSWORD=... python scripts/fetch_bct.py
  BCT_OPER_CD=SKR,HAS DAYS_BACK=7 DAYS_AHEAD=30 SITE_PASSWORD=... python scripts/fetch_bct.py

사이트: https://info.bct2-4.com/infoservice/index.html (Nexacro 화면, 데이터는 /nxCtr.do 로 XML 조회)
암호화 형식은 scripts/fetch_bptc.py 와 같습니다.
"""
import html
import http.cookiejar
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_bptc import KST, encrypt  # noqa: E402  (같은 암호화 형식 사용)

BASE = "https://info.bct2-4.com"
OPERS = [s.strip().upper() for s in os.environ.get("BCT_OPER_CD", "SKR,HAS").split(",") if s.strip()]
DAYS_BACK = int(os.environ.get("DAYS_BACK", "7"))
DAYS_AHEAD = int(os.environ.get("DAYS_AHEAD", "30"))
UA = "Mozilla/5.0 (berth-status-dashboard)"

_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))


def _xml_esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _post(path, body):
    req = urllib.request.Request(
        BASE + path + "?version=1.0.0",
        data=body.encode("utf-8"),
        headers={"Content-Type": "text/xml; charset=UTF-8", "User-Agent": UA,
                 "Referer": BASE + "/infoservice/index.html"},
        method="POST",
    )
    with _opener.open(req, timeout=60) as resp:
        return resp.read().decode("utf-8", errors="replace")


def _dataset(ds_id, cols):
    """Nexacro 요청용 Dataset XML (행 1개)."""
    info = "".join(f'<Column id="{k}" type="STRING" size="256"/>' for k in cols)
    row = "".join(f'<Col id="{k}">{_xml_esc(v)}</Col>' for k, v in cols.items() if v is not None)
    return f'<Dataset id="{ds_id}"><ColumnInfo>{info}</ColumnInfo><Rows><Row>{row}</Row></Rows></Dataset>'


def _root(params, datasets):
    p = "".join(f'<Parameter id="{k}">{_xml_esc(v)}</Parameter>' for k, v in params.items())
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<Root xmlns="http://www.nexacroplatform.com/platform/dataset">'
            f"<Parameters>{p}</Parameters>{datasets}</Root>")


def _rows(xml):
    """응답 XML 의 첫 번째 Dataset 행들을 dict 목록으로."""
    code = re.search(r'<Parameter id="ErrorCode"[^>]*>(-?\d+)<', xml)
    if code and code.group(1) != "0":
        raise RuntimeError(f"BCT 조회 오류 (ErrorCode {code.group(1)})")
    return [
        {k: html.unescape(v).strip() for k, v in re.findall(r'<Col id="(\w+)">(.*?)</Col>', r, re.S)}
        for r in re.findall(r"<Row>(.*?)</Row>", xml, re.S)
    ]


def login():
    """비로그인 세션 쿠키 발급 (이게 없으면 /nxCtr.do 가 ErrorCode -600 을 돌려줌)."""
    _post("/com/SsoCtr/login_token.do",
          _root({}, _dataset("ds_cond", {"token": None, "isLogin": None, "mobileMode": "no"})))


def query(sql_id, cond):
    body = _root({"styZoncd": "1510SP", "method": "getList", "sqlId": sql_id, "useIudSql": "", "dao": ""},
                 _dataset("input1", cond))
    return _rows(_post("/nxCtr.do", body))


def to_iso(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        return datetime.strptime(s, "%Y-%m-%d %H:%M").replace(tzinfo=KST).isoformat()
    except ValueError:
        return None


def num(s):
    try:
        return int(float(str(s).replace(",", "")))
    except ValueError:
        return 0


def work_status(vsl, voy, year):
    """본선 작업 현황: QC별 완료(finish)·잔여(work) 합계와 작업률."""
    rows = query("ist_030Qry.selectList", {"istVessel": vsl, "istVoyage": voy, "istVoyageYear": year})
    qc = [r for r in rows if "qcNo" in r]
    if not qc:
        return None
    s = lambda k: sum(num(r.get(k)) for r in qc)  # noqa: E731
    dis = {"total": s("totalDis"), "done": s("finishDis"), "remain": s("workDis")}
    lod = {"total": s("totalLod"), "done": s("finishLod"), "remain": s("workLod")}
    total = dis["total"] + lod["total"]
    prog = round((dis["done"] + lod["done"]) / total * 100) if total else None
    return {"progress": prog, "discharge": dis, "load": lod}


def convert(r):
    berth = re.match(r"\s*(\d+)\s*\(?\s*([SP]?)", r.get("plvBerth", ""))
    arrived = r.get("atbYn") == "Y"
    departed = r.get("atdYn") == "Y"
    state = {"Working": "working", "Departed": "departed", "Planned": "planned"}.get(r.get("plvStatus", ""), "")
    return {
        "terminal": "BCT",
        "berth": berth.group(1) if berth else r.get("plvBerth", ""),
        "voyage": f'{r.get("plvVsl", "")}-{r.get("plvVoy", "")}',
        "vessel": r.get("cdvName", ""),
        "side": berth.group(2) if berth else "",
        "operator": r.get("cdvOperator", ""),
        "eta": None if arrived else to_iso(r.get("plvAtb")),   # 접안 전이면 예정시각
        "ata": to_iso(r.get("plvAtb")) if arrived else None,   # 접안했으면 실제 접안시각
        "work_done": None,
        "etd": to_iso(r.get("plvAtd")),                        # 출항(예정)시각
        "departed": departed,
        "cargo_close": to_iso(r.get("cct")),
        "discharge": num(r.get("plvDisvan", 0)),
        "load": num(r.get("plvLodvan", 0)),
        "shifting": num(r.get("plvShiftvan", 0)),
        "transship": 0,
        "route": r.get("plvRoute", ""),
        "quarantine": r.get("plvQuarantine", ""),
        "voyage_in": r.get("plvEvoyin", ""),
        "voyage_out": r.get("plvEvoyout", ""),
        "agent": r.get("lineCop", ""),
        "state": state,
        "_key": (r.get("plvVsl", ""), r.get("plvVoy", ""), r.get("plvYear", "")),
    }


def main():
    password = os.environ.get("SITE_PASSWORD", "")
    if not password:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다. (GitHub → Settings → Secrets and variables → Actions)")
    now = datetime.now(KST)
    start = (now - timedelta(days=DAYS_BACK)).date()
    end = (now + timedelta(days=DAYS_AHEAD)).date()

    login()
    rows = query("ist_010Qry.selectVslVoyList", {
        "istFrdate": f"{start:%Y%m%d}", "istTodate": f"{end:%Y%m%d}", "istRoute": None, "istOper": None,
    })
    calls = [convert(r) for r in rows if r.get("cdvOperator", "").upper() in OPERS]

    # 작업 중인 모선의 본선 작업률 — 실패해도 스케줄은 저장
    working = 0
    for c in calls:
        c["work"] = None
        if c["state"] == "working":
            working += 1
            try:
                c["work"] = work_status(*c["_key"])
            except Exception as e:  # noqa: BLE001
                print(f"경고: {c['vessel']} 본선작업현황 수집 실패: {e}", file=sys.stderr)
        del c["_key"]

    payload = {
        "source": "BCT berth status (list)",
        "operator": "/".join(OPERS),
        "period": {"from": start.isoformat(), "to": end.isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "count": len(calls),
        "calls": calls,
    }
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "bct.enc.js").write_text("window.BCT_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    print(f"BCT {'/'.join(OPERS)}: {len(calls)}건 저장 ({start} ~ {end}), 작업중 {working}척 (전체 {len(rows)}건 중)")


if __name__ == "__main__":
    main()
