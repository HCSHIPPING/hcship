#!/usr/bin/env python3
"""매주 금요일 발행되는 한국·일본 항행통보와 보정도 목록을 모아
사이트 비밀번호로 암호화한 data/nm.enc.js 로 저장합니다.

- 한국: 국립해양조사원 항행통보 (국문 PDF·HWP, 영문 PDF, 보정도 통합 PDF) + 해도별 보정도
    https://www.khoa.go.kr/kcom/cnt/selectContentsPage.do?cntId=31302000  (항행통보)
    https://www.khoa.go.kr/kcom/cnt/selectContentsPage.do?cntId=31303000  (보정도)
- 일본: 해상보안청 해양정보부 水路通報(일문·영문) + 海図別補正図
        + 올해 연간·색인·임시 간행물 (水路通報要覧/ANNUAL EDITION, 索引/Numerical Index,
          一時関係及び予告一覧/TEMPORARY & PRELIMINARY, 在日米軍海上訓練区域/U.S. Forces Sea Training Areas)
    https://www1.kaiho.mlit.go.jp/TUHO/tuho/nm.html
- 기간: 최근 NM_WEEKS(기본 12)주

간행물은 일주일에 한 번 나오므로, 5분마다 도는 예약 실행에서는 NM_REFRESH_MIN(기본 60)분마다만
새로 조회하고 그 사이에는 지금 배포된 목록을 그대로 다시 씁니다. (push·수동 실행은 항상 새로 조회)
  SITE_PASSWORD=... python scripts/fetch_nm.py
  python scripts/fetch_nm.py --dry      (암호화·저장 없이 결과만 출력)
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
from fetch_ais import decrypt  # noqa: E402

KHOA = "https://www.khoa.go.kr"
JCG = "https://www1.kaiho.mlit.go.jp"
SITE = os.environ.get("SITE_URL", "https://hcshipping.github.io/hcship/")
WEEKS = int(os.environ.get("NM_WEEKS", "12"))
REFRESH_MIN = int(os.environ.get("NM_REFRESH_MIN", "60"))
DRY = "--dry" in sys.argv
UA = "Mozilla/5.0 (nm-publication-list)"


def get(url, form=None, tries=4):
    data = urllib.parse.urlencode(form).encode("utf-8") if form is not None else None
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, data=data, headers={"User-Agent": UA})
            if data is not None:
                req.add_header("Content-Type", "application/x-www-form-urlencoded")
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", errors="replace")
        except Exception as e:  # noqa: BLE001  (연결 끊김·타임아웃 → 다시 시도)
            last = e
            time.sleep(2 + i * 3)
    raise RuntimeError(f"{url} 조회 실패 ({tries}회 시도): {last}")


def text(s):
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", s or ""))).replace("\xa0", " ").strip()


# ---------------------------------------------------------------- 한국 (국립해양조사원)
def kr_notices(start, end):
    """항행통보 발행호수별 파일 (최근 호가 먼저)."""
    out, seen = [], set()
    for page in range(1, 6):
        t = get(KHOA + "/iframe/inform/list.do", {
            "currtPg": page, "isSearchAll": "N", "sgrp": "A01", "cmsCd": "CM1239", "pnum": 1, "cnum": 1,
            "oldnewView": "new", "sy": start.year, "sm": start.month, "sd": start.day,
            "ey": end.year, "em": end.month, "ed": end.day,
        })
        blocks = re.split(r'<input type="checkbox" id="check\d+"', t)[1:]   # 호수별 묶음
        new = 0
        for b in blocks:
            m = re.search(r"발행호수\s*:\s*<strong[^>]*>(\d+)</strong>.*?발행일\s*:\s*<strong[^>]*>([\d.]+)</strong>", b, re.S)
            if not m:
                continue
            no, d = int(m.group(1)), m.group(2).replace(".", "-")
            if (d, no) in seen:
                continue
            seen.add((d, no))
            new += 1
            files = []
            for fm in re.finditer(r'<span class="left">(.*?)</span>.*?<a href="([^"]+)">(.*?)</a>', b, re.S):
                label, url, name = text(fm.group(1)), html.unescape(fm.group(2)), text(fm.group(3))
                sz = re.search(r"\(([\d.]+\s*[KMG]?B)\)\s*$", name)
                files.append({"label": label, "name": re.sub(r"\([\d.]+\s*[KMG]?B\)\s*$", "", name).strip(),
                              "size": sz.group(1) if sz else "", "url": KHOA + url})
            out.append({"no": no, "date": d, "files": files, "tracings": []})
        pg = re.search(r"페이지\s*(\d+)\s*/\s*(\d+)", text(t))
        if not new or (pg and int(pg.group(1)) >= int(pg.group(2))):
            break
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


def kr_tracings(years):
    """해도별 보정도: {(연도, 호수): {'para': 항, 'charts': [{chart, url}]}}"""
    res = {}
    for y in years:
        for page in range(1, 8):
            t = get(f"{KHOA}/iframe/compensation/list.do?currtPg={page}&cmsCd=CM0199&srcTemp={y}")
            parts = re.split(r"<thead>", t)[1:]
            for p in parts:
                h = re.search(r"(\d{4})년\s*제(\d+)호\s*제([\d,\s]+)항", text(p[:400]))
                if not h:
                    continue
                charts = [{"chart": text(a.group(2)), "url": KHOA + html.unescape(a.group(1))}
                          for a in re.finditer(r'<a href="(/iframe/compensation/fileDownload[^"]+)">(.*?)</a>', p.split("</table>")[0], re.S)]
                res[(int(h.group(1)), int(h.group(2)))] = {"para": h.group(3).strip(), "charts": charts}
            pg = re.search(r"페이지\s*(\d+)\s*/\s*(\d+)", text(t))
            if not pg or int(pg.group(1)) >= int(pg.group(2)) or not parts:
                break
            if min((k[1] for k in res if k[0] == y), default=99) <= 1:
                break
    return res


# ---------------------------------------------------------------- 일본 (해상보안청)
def xml_members(t):
    return [{k: html.unescape(v).strip() for k, v in re.findall(r"<(\w+)>(.*?)</\1>", m, re.S)}
            for m in re.findall(r"<Member>(.*?)</Member>", t, re.S)]


def jp_lists(y):
    """그 해 일본 水路通報 목록: 일문(JP) 항목마다 같은 파일 번호의 영문(EG) 제목·주소를 붙임."""
    def full(u):
        return JCG + u if u.startswith("/") else u
    eg = {}
    try:
        for m in xml_members(get(JCG + "/TUHO/tuho/cgi/notices.cgi", {"YEAR": y, "LANG": "EG"})):
            eg[m.get("url", "").rsplit("/", 1)[-1]] = (m.get("title", ""), full(m.get("url", "")))
    except Exception as e:  # noqa: BLE001  (영문 목록이 없어도 일문 목록은 씀)
        print(f"경고: 일본 영문 목록 {y} 조회 실패: {e}", file=sys.stderr)
    rows = []
    for m in xml_members(get(JCG + "/TUHO/tuho/cgi/notices.cgi", {"YEAR": y, "LANG": "JP"})):
        dm = re.match(r"(\d+)月(\d+)日", m.get("press_date", ""))
        if not dm:
            continue
        te, ue = eg.get(m.get("url", "").rsplit("/", 1)[-1], ("", ""))
        rows.append({**m, "date": f"{y}-{int(dm.group(1)):02d}-{int(dm.group(2)):02d}",
                     "url": full(m.get("url", "")), "title_en": te, "url_en": ue})
    return rows


def special_kind(r):
    s = (r.get("title_en", "") + " " + r.get("title", "")).upper()
    if "TEMPORARY" in s or "一時関係" in s:
        return "temp"
    if "TRAINING" in s or "訓練" in s:
        return "usf"
    if "INDEX" in s or "索引" in s:
        return "index"
    if "ANNUAL" in s or "要覧" in s:
        return "annual"
    return "other"


def jp_notices(start, end):
    """(최근 주간 호 목록, 올해 연간·색인·임시 간행물 목록)"""
    issues, specials = {}, []
    years = sorted({start.year, end.year})
    by_year = {y: jp_lists(y) for y in years}
    for y in years:
        for m in by_year[y]:
            d = m["date"]
            nm = re.match(r"第(\d+)号$", m.get("title", ""))
            if not nm and y == end.year:
                specials.append({"date": d, "kind": special_kind(m), "title": m.get("title", ""), "url": m["url"],
                                 "title_en": html.unescape(m["title_en"]), "url_en": m["url_en"]})
            if not (f"{start}" <= d <= f"{end}"):
                continue
            it = issues.setdefault(d, {"no": None, "date": d, "title": "", "url": "", "url_en": "", "extra": [],
                                       "tracing_id": "", "tracings": []})
            if nm:
                it.update(no=int(nm.group(1)), title=m["title"], url=m["url"], url_en=m["url_en"],
                          tracing_id=m.get("hoseizu_url", ""))
            else:
                it["extra"].append({"title": m.get("title", ""), "url": m["url"],
                                    "title_en": html.unescape(m["title_en"]), "url_en": m["url_en"]})
    # 올해 연간판이 아직 없으면(연초) 작년 연간판·색인을 함께 보여 줌
    if not any(s["kind"] == "annual" for s in specials):
        try:
            for m in jp_lists(end.year - 1):
                if not re.match(r"第\d+号$", m.get("title", "")) and special_kind(m) in ("annual", "index", "usf"):
                    specials.append({"date": m["date"], "kind": special_kind(m), "title": m.get("title", ""), "url": m["url"],
                                     "title_en": html.unescape(m["title_en"]), "url_en": m["url_en"]})
        except Exception as e:  # noqa: BLE001
            print(f"경고: 일본 작년 목록 조회 실패: {e}", file=sys.stderr)
    specials.sort(key=lambda s: s["date"], reverse=True)
    out = sorted(issues.values(), key=lambda x: x["date"], reverse=True)
    for it in out:
        if it["tracing_id"]:
            try:
                rows = xml_members(get(JCG + "/TUHO/tuho/cgi/hoseizu.cgi", {"NO": it["tracing_id"], "LANG": "JP"}))
            except Exception as e:  # noqa: BLE001
                print(f"경고: 일본 補正図 {it['tracing_id']} 조회 실패: {e}", file=sys.stderr)
                rows = []
            charts = {}
            for r in rows:
                c = charts.setdefault(r.get("kaizu_label", ""), {"chart": r.get("kaizu_label", ""), "parts": []})
                c["parts"].append({"label": r.get("kosu", ""), "url": JCG + r.get("pdf_path", "")})
            it["tracings"] = list(charts.values())
        del it["tracing_id"]
    return out, specials


# ---------------------------------------------------------------- 저장
def previous(password):
    try:
        req = urllib.request.Request(SITE + "data/nm.enc.js?t=" + str(int(time.time())), headers={"User-Agent": UA})
        with urllib.request.urlopen(req, timeout=20) as r:
            txt = r.read().decode("utf-8")
        return txt, decrypt(json.loads(txt[txt.index("{"):txt.rindex("}") + 1]), password)
    except Exception:  # noqa: BLE001
        return None, None


def main():
    password = os.environ.get("SITE_PASSWORD", "")
    if not password and not DRY:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다. (GitHub → Settings → Secrets and variables → Actions)")
    out = Path(__file__).resolve().parent.parent / "data"
    now = datetime.now(KST)

    # 예약 실행에서는 마지막 조회 후 REFRESH_MIN 분이 지나지 않았으면 배포된 목록을 그대로 씀
    if not DRY and os.environ.get("GITHUB_EVENT_NAME") == "schedule":
        txt, prev = previous(password)
        if prev and prev.get("fetched_at"):
            age = (now - datetime.fromisoformat(prev["fetched_at"])).total_seconds() / 60
            if age < REFRESH_MIN:
                out.mkdir(exist_ok=True)
                (out / "nm.enc.js").write_text(txt, encoding="utf-8")
                print(f"NM: 마지막 조회 {age:.0f}분 전 → 배포된 목록 그대로 사용 (한국 {len(prev['kr'])}호, 일본 {len(prev['jp'])}호)")
                return

    start = (now - timedelta(weeks=WEEKS)).date()
    kr, jp, jp_special, errs = [], [], [], []
    try:
        kr = kr_notices(start, now.date())
        tr = kr_tracings(sorted({int(x["date"][:4]) for x in kr}))
        for x in kr:
            t = tr.get((int(x["date"][:4]), x["no"]))
            if t:
                x["para"], x["tracings"] = t["para"], t["charts"]
    except Exception as e:  # noqa: BLE001
        errs.append(f"한국: {e}")
    try:
        jp, jp_special = jp_notices(start, now.date())
    except Exception as e:  # noqa: BLE001
        errs.append(f"일본: {e}")
    if not kr and not jp:
        sys.exit("항행통보 목록을 가져오지 못했습니다. " + " / ".join(errs))
    for e in errs:
        print("경고:", e, file=sys.stderr)

    payload = {
        "period": {"from": start.isoformat(), "to": now.date().isoformat()},
        "updated_at": now.isoformat(timespec="seconds"),
        "fetched_at": now.isoformat(timespec="seconds"),
        "errors": errs,
        "kr": kr,
        "jp": jp,
        "jp_special": jp_special,
    }
    if DRY:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        return
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "nm.enc.js").write_text("window.NM_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    k0 = f"제{kr[0]['no']}호({kr[0]['date']})" if kr else "-"
    j0 = f"第{jp[0]['no']}号({jp[0]['date']})" if jp else "-"
    print(f"NM: 한국 {len(kr)}호 (최신 {k0}), 일본 {len(jp)}호 (최신 {j0}) 저장")


if __name__ == "__main__":
    main()
