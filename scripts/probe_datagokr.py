"""임시 점검: data.go.kr 해양수산부 API 문서(항목 이름)와 호출 가능 여부만 출력. 인증키는 가림."""
import json, os, re, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone
KEY = os.environ.get("DATA_GO_KR_KEY", "").strip()
print("key set:", bool(KEY), "len:", len(KEY))
def get(url, timeout=30):
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (portal-probe)"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "replace")
    except Exception as e:
        return 0, f"{type(e).__name__}: {e}"
def mask(s):
    return s.replace(KEY, "***").replace(urllib.parse.quote(KEY, safe=""), "***") if KEY else s
# 1) 문서(swagger)에서 경로·요청 변수·응답 항목 이름
for did in sys.argv[1:]:
    st, body = get(f"https://www.data.go.kr/catalog/{did}/openapi.json")
    print(f"\n=== catalog {did}: HTTP {st}, {len(body)} bytes")
    try:
        j = json.loads(body)
    except Exception:
        print(mask(body[:300])); continue
    print("name:", j.get("name")); print("distribution:", json.dumps(j.get("distribution"), ensure_ascii=False)[:800])
    print("title:", j.get("info", {}).get("title"), "| host:", j.get("host"), "| basePath:", j.get("basePath"), "| servers:", j.get("servers"))
    for path, ops in (j.get("paths") or {}).items():
        for m, op in ops.items():
            ps = [f"{p.get('name')}{'*' if p.get('required') else ''}({(p.get('description') or '')[:24]})" for p in op.get("parameters", [])]
            print(f"- {m.upper()} {path} :: {op.get('summary') or op.get('description','')[:60]}")
            print("    params:", ", ".join(ps))
    defs = j.get("definitions") or (j.get("components") or {}).get("schemas") or {}
    for name, d in defs.items():
        props = d.get("properties") or {}
        if props:
            print(f"  schema {name}:", ", ".join(f"{k}({(v.get('description') or '')[:14]})" for k, v in props.items())[:900])
# 2) 선박제원 데이터셋 찾기 (포털 검색 결과 제목·번호만)
st, body = get("https://www.data.go.kr/tcs/dss/selectDataSetList.do?dType=API&keyword=" + urllib.parse.quote("선박제원") + "&perPage=20")
print(f"\n=== search 선박제원: HTTP {st}")
seen = set()
for m in re.finditer(r'/data/(\d+)/openapi\.do', body):
    did = m.group(1)
    if did in seen: continue
    seen.add(did)
    seg = re.sub(r"<[^>]+>", " ", body[m.end():m.end() + 600])
    print(" ", did, re.sub(r"\s+", " ", seg).strip()[:90])
# 3) 실제 호출 (응답 앞부분만, 키는 가림)
kst = datetime.now(timezone(timedelta(hours=9)))
d0, d1 = (kst - timedelta(days=1)).strftime("%Y%m%d"), kst.strftime("%Y%m%d")
tries = [
    ("CntlVssl2/Info", {"prtAgCd": "020"}),
    ("CntlVssl2/Info", {"prtAgCd": "020", "sde": d0, "ede": d1}),
]
for path, q in tries:
    for typ in ({},):
        qs = urllib.parse.urlencode({"serviceKey": KEY, "pageNo": 1, "numOfRows": 3, **q, **typ})
        st, body = get(f"https://apis.data.go.kr/1192000/{path}?{qs}")
        print(f"\n=== call {path} {typ or 'xml'}: HTTP {st}, {len(body)} bytes")
        print(mask(re.sub(r"\s+", " ", body))[:700])
