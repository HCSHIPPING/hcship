#!/usr/bin/env python3
"""aisstream.io 에서 MT OCEAN ACE 11 의 AIS 위치를 받아 사이트 비밀번호로 암호화한 data/ais.enc.js 로 저장합니다.

- aisstream.io 무료 API (웹소켓). 키는 GitHub Secrets 의 AISSTREAM_API_KEY
- AIS_LISTEN 초(기본 90초) 동안 그 선박의 위치 보고를 기다림
- 이번에 못 받으면 지금 배포된 사이트의 ais.enc.js 를 풀어 마지막 위치를 그대로 유지 (수신 시각 표시)

GitHub Actions에서 5분마다 실행됩니다. 필요 패키지: cryptography, websockets
  AISSTREAM_API_KEY=... SITE_PASSWORD=... python scripts/fetch_ais.py
  AISSTREAM_API_KEY=... python scripts/fetch_ais.py --dry
"""
import asyncio
import base64
import hashlib
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from fetch_bptc import KDF_ITER, KDF_SALT, KST, encrypt  # noqa: E402  (같은 암호화 형식 사용)

MMSI = os.environ.get("AIS_MMSI", "440365000")
LISTEN = int(os.environ.get("AIS_LISTEN", "90"))
SITE = os.environ.get("SITE_URL", "https://hcshipping.github.io/hcship/")
DRY = "--dry" in sys.argv
WS_URL = "wss://stream.aisstream.io/v0/stream"
NAV = {0: "항해 중(기관)", 1: "묘박", 2: "조종 불능", 3: "조종 제한", 4: "흘수 제약", 5: "계류(접안)",
       6: "좌초", 7: "어로 중", 8: "항해 중(범주)", 15: "정보 없음"}


async def listen(key):
    import websockets

    sub = {"APIKey": key, "BoundingBoxes": [[[-90, -180], [90, 180]]], "FiltersShipMMSI": [MMSI],
           "FilterMessageTypes": ["PositionReport", "StandardClassBPositionReport", "ShipStaticData"]}
    pos, static, n = None, None, 0
    deadline = time.monotonic() + LISTEN
    async with websockets.connect(WS_URL, open_timeout=20) as ws:
        await ws.send(json.dumps(sub))
        while time.monotonic() < deadline:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=max(1, deadline - time.monotonic()))
            except asyncio.TimeoutError:
                break
            msg = json.loads(raw)
            if "error" in msg:
                raise RuntimeError(f"aisstream 오류: {msg['error']}")
            n += 1
            t, meta = msg.get("MessageType"), msg.get("MetaData", {})
            body = msg.get("Message", {}).get(t, {})
            if t in ("PositionReport", "StandardClassBPositionReport"):
                pos = {
                    "lat": round(meta.get("latitude", body.get("Latitude")), 5),
                    "lon": round(meta.get("longitude", body.get("Longitude")), 5),
                    "sog": body.get("Sog"), "cog": body.get("Cog"),
                    "heading": None if body.get("TrueHeading") in (None, 511) else body.get("TrueHeading"),
                    "nav": NAV.get(body.get("NavigationalStatus"), ""),
                    "time": meta.get("time_utc"), "name": (meta.get("ShipName") or "").strip(),
                }
                break                                      # 위치 하나면 충분
            if t == "ShipStaticData":
                static = {"destination": (body.get("Destination") or "").strip(), "eta": body.get("Eta")}
    return pos, static, n


def decrypt(E, password):
    from cryptography.hazmat.primitives import padding
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes

    key = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), KDF_SALT, KDF_ITER, 32)
    d = Cipher(algorithms.AES(key), modes.CBC(base64.b64decode(E["iv"]))).decryptor()
    data = d.update(base64.b64decode(E["ct"])) + d.finalize()
    u = padding.PKCS7(128).unpadder()
    return json.loads(u.update(data) + u.finalize())


def previous(password):
    """지금 배포된 사이트의 마지막 위치 (없으면 None)."""
    try:
        req = urllib.request.Request(SITE + "data/ais.enc.js?t=" + str(int(time.time())),
                                     headers={"User-Agent": "Mozilla/5.0 (portal-ais)"})
        with urllib.request.urlopen(req, timeout=20) as r:
            txt = r.read().decode("utf-8")
        return decrypt(json.loads(txt[txt.index("{"):txt.rindex("}") + 1]), password)
    except Exception:  # noqa: BLE001
        return None


def main():
    key = os.environ.get("AISSTREAM_API_KEY", "").strip()
    password = os.environ.get("SITE_PASSWORD", "")
    if not key:
        print("AISSTREAM_API_KEY 가 없어 AIS 수집을 건너뜁니다. (GitHub → Settings → Secrets and variables → Actions)")
        return
    if not password and not DRY:
        sys.exit("SITE_PASSWORD 가 설정되지 않았습니다.")
    now = datetime.now(KST)
    pos, static, n = asyncio.run(listen(key))
    fresh = pos is not None
    prev = None if DRY else previous(password)
    if not pos and prev and prev.get("position"):
        pos = prev["position"]                             # 이번에 못 받으면 마지막 위치 유지
    if not static and prev:
        static = prev.get("static")
    payload = {"source": "aisstream.io", "mmsi": MMSI, "updated_at": now.isoformat(timespec="seconds"),
               "fresh": fresh,
               "position": pos, "static": static}
    state = f"{pos['lat']}, {pos['lon']} ({pos['time']})" if pos else "위치 없음"
    if DRY:
        print(json.dumps(payload, ensure_ascii=False, indent=1))
        print(f"AIS {MMSI}: 이번 수신 {n}건, {state}")
        return
    if not pos:
        print(f"AIS {MMSI}: {LISTEN}초 동안 수신 없음, 이전 위치도 없음 → 저장 안 함")
        return
    out = Path(__file__).resolve().parent.parent / "data"
    out.mkdir(exist_ok=True)
    enc = encrypt(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), password)
    (out / "ais.enc.js").write_text("window.AIS_ENC = " + json.dumps(enc) + ";\n", encoding="utf-8")
    print(f"AIS {MMSI}: 이번 수신 {n}건, {'새 위치' if fresh else '이전 위치 유지'} {state}")


if __name__ == "__main__":
    main()
