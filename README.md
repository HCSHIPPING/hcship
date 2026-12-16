# HC GROUP PORTAL SYSTEM

에이치씨해운(주) · 에이치씨진성(주) 업무 효율화를 위한 내부 업무 현황 포털 (비밀번호 보호).

```
메인
├─ 에이치씨해운(주)
│   ├─ MT OCEAN ACE 11호 업무   (준비 중)
│   ├─ CLS KOREA호 업무          → SINOKOR 선대 현황  (#/hcshipping/cls-korea)
│                                  SINOKOR 선대 현황 · BCT (#/hcshipping/cls-korea/bct)
│                                  SINOKOR 선대 현황 · PNC (#/hcshipping/cls-korea/pnc)
│   ├─ 주요 지수                 → USD 환율(하나은행) · 국제유가 Dubai·Brent·WTI (#/hcshipping/fx)
│   └─ 항행간행물                → 한국·일본 항행통보 · 보정도 (#/hcshipping/nm)
└─ 에이치씨진성(주)
    ├─ 오리엔트조선소            (준비 중)
    ├─ 삼성중공업                (준비 중)
    └─ 선박 폐기물 수거          (준비 중)
```
회사·업무 목록은 `index.html` 의 `ORG` 에서 관리합니다.

## CLS KOREA호 업무 · SINOKOR 선대 현황

BPTC(신선대·감만 터미널) 정보조회서비스의 **선석배정 현황(T)** 과 메인 화면 **본선작업현황**에서
선사코드 `SKR`, `HAS`(흥아) 모선을 5분마다 자동 수집해 GitHub Pages 한 페이지로 보여줍니다.

같은 화면의 **SINOKOR · BCT** 탭은 BCT(부산컨테이너터미널) 정보서비스의 **선석 배정현황(목록)** 과
**본선 작업 현황**(QC별 완료·잔여량)에서 선사코드 `SKR`, `HAS`(흥아) 모선을 같은 방식으로 수집합니다.

**SINOKOR · PNC** 탭은 PNC(부산신항만) 정보조회서비스의 **선석배정현황(T)** 목록에서 `SKR`, `HAS` 모선을 수집합니다.
(PNC 목록에는 실제/예정 구분이 없어 접안·출항 시각과 현재 시각으로 상태를 판단하며, 본선 작업률은 없습니다.)

- 지금 접안 중인 선박 (본선 작업률 %, 양하·적하 완료/잔여, 출항까지 남은 시간)
- 선석별 타임라인 (어제 ~ 7일 후)
- 항차별 스케줄 표 / 선박별 요약 (검색·필터·정렬)
- 조회 범위: 오늘 기준 **7일 전 ~ 30일 후**

## 주요 지수 · USD 환율 (하나은행)

하나은행 고시환율에서 USD 환율을 5분마다 수집해 **10일 전 ~ 오늘**을 한 화면(추이 차트 + 일자별 표)에서 비교합니다.
- 일자별: 하나은행 *기간환율변동* 의 **최초 고시회차** 환율 (매매기준율, 현찰 사실/파실 때, 송금 보낼/받을 때)
- 오늘 현재: *일중환율변동* 의 **최신 고시회차** 환율
- 전일 대비는 직전 영업일 매매기준율과 비교해 계산

## 주요 지수 · 국제유가 (오피넷)

오피넷(한국석유공사) 국제유가에서 **Dubai(현물) · Brent(ICE 선물) · WTI(NYMEX 선물)** 일간 가격($/bbl)을 5분마다 수집해
**10일 전 ~ 오늘**을 같은 화면(유종별 KPI, 세 유종 추이 차트, 일자별 표)에서 비교합니다.
- 오피넷은 현지 거래일(T) 가격을 다음 날(T+1, 화~토)에 올립니다. 휴장일(가격 0)은 '-' 로 표시합니다.
- 전일 대비는 유종별 직전 거래일 가격과 비교해 계산

## 항행간행물 · 한국·일본 항행통보 · 보정도

매주 금요일 발행되는 항행통보와 보정도를 **최근 12주** 목록으로 보여 줍니다. 파일은 각 기관 사이트에서 바로 내려받습니다.
- 한국(국립해양조사원): 호별 국문 PDF · 영문 PDF · 국문 HWP · 보정도 전체 PDF, 해도별 보정도
- 일본(해상보안청 해양정보부): 호별 水路通報 PDF(일문·영문), 海図別補正図
- 일본 연간·색인·임시 간행물(올해 전체): ANNUAL EDITION(要覧), Numerical Index(索引), LIST OF TEMPORARY & PRELIMINARY NOTICES(一時関係及び予告一覧), List of Sea Training Areas used by U.S. Forces, Japan — 일문·영문 PDF
- 해도 번호로 찾기: 입력한 해도의 보정도가 있는 호만 진하게 표시
- 주 1회 발행이라 예약 실행에서는 1시간마다만 새로 조회합니다 (`NM_REFRESH_MIN=60`, 기간 `NM_WEEKS=12`).

## 구성
| 파일 | 역할 |
|---|---|
| `index.html` | 대시보드 (외부 라이브러리 없음) |
| `data/skr.enc.js`, `data/bct.enc.js`, `data/pnc.enc.js`, `data/fx.enc.js`, `data/oil.enc.js`, `data/nm.enc.js`, `data/ais.enc.js` | 수집된 데이터 (암호화, 배포 때마다 생성) |
| `scripts/fetch_bptc.py` | BPTC SKR·HAS 수집 스크립트 (`OPER_CD=SKR,HAS`) |
| `scripts/fetch_bct.py` | BCT SKR·HAS 수집 스크립트 (`BCT_OPER_CD=SKR,HAS`) |
| `scripts/fetch_ais.py` | OCEAN ACE 11 AIS 위치 수집 (aisstream.io, Secrets 에 `AISSTREAM_API_KEY` 필요) |
| `scripts/fetch_fx.py` | 하나은행 USD 환율 수집 스크립트 (`FX_DAYS=10`) |
| `scripts/fetch_oil.py` | 오피넷 국제유가 Dubai·Brent·WTI 수집 스크립트 (`OIL_DAYS=10`) |
| `scripts/fetch_nm.py` | 한국·일본 항행통보 · 보정도 목록 수집 스크립트 (`NM_WEEKS=12`) |
| `scripts/fetch_pnc.py` | PNC SKR·HAS 수집 스크립트 (`PNC_OPER_CD=SKR,HAS`) |
| `scripts/fetch_bptc.ps1` | 같은 수집을 Windows에서 수동 실행할 때 |
| `.github/workflows/update.yml` | 5분마다 수집 → Pages 배포 |

## 처음 설정 (1회)
1. GitHub에서 새 저장소를 만들고 이 폴더의 파일을 모두 올립니다 (`.github` 폴더 포함).
2. 저장소 **Settings → Pages → Build and deployment → Source** 를 **GitHub Actions** 로 선택.
3. **Actions** 탭 → *Update berth data (SINOKOR · BPTC, BCT)* → **Run workflow** 로 첫 실행.
4. 완료되면 `https://<계정>.github.io/<저장소>/` 에서 확인.

다른 선사도 보려면 워크플로의 실행 단계에 `env: OPER_CD: XXX` 를 넣으면 됩니다.

> 참고: SINOKOR 데이터는 BPTC 운영 터미널(신선대·감만), BCT·PNC 탭 데이터는 각 터미널에 기항하는 항차만 포함합니다.
> 다른 터미널(HJNC, HPNT, BNCT 등)·해외 기항지 일정은 포함되지 않습니다.
