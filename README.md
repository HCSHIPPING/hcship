# HC Port Watch

에이치씨해운(주) · 에이치씨진성(주) 업무 효율화를 위한 SINOKOR(SKR) 선대 접안·본선작업 현황판.

BPTC(신선대·감만 터미널) 정보조회서비스의 **선석배정 현황(T)** 과 메인 화면 **본선작업현황**에서
선사코드 `SKR` 모선을 30분마다 자동 수집해 GitHub Pages 한 페이지로 보여줍니다.

- 지금 접안 중인 선박 (본선 작업률 %, 양하·적하 완료/잔여, 출항까지 남은 시간)
- 선석별 타임라인 (어제 ~ 7일 후)
- 항차별 스케줄 표 / 선박별 요약 (검색·필터·정렬)
- 조회 범위: 오늘 기준 **7일 전 ~ 30일 후**

## 구성
| 파일 | 역할 |
|---|---|
| `index.html` | 대시보드 (외부 라이브러리 없음) |
| `data/skr.json`, `data/skr.js` | 수집된 데이터 |
| `scripts/fetch_bptc.py` | 수집 스크립트 (GitHub Actions에서 실행) |
| `scripts/fetch_bptc.ps1` | 같은 수집을 Windows에서 수동 실행할 때 |
| `.github/workflows/update.yml` | 30분마다 수집 → 커밋 → Pages 배포 |

## 처음 설정 (1회)
1. GitHub에서 새 저장소를 만들고 이 폴더의 파일을 모두 올립니다 (`.github` 폴더 포함).
2. 저장소 **Settings → Pages → Build and deployment → Source** 를 **GitHub Actions** 로 선택.
3. **Actions** 탭 → *Update SKR berth data* → **Run workflow** 로 첫 실행.
4. 완료되면 `https://<계정>.github.io/<저장소>/` 에서 확인.

다른 선사도 보려면 워크플로의 실행 단계에 `env: OPER_CD: XXX` 를 넣으면 됩니다.

> 참고: 이 데이터는 BPTC 운영 터미널(신선대·감만)에 기항하는 항차만 포함합니다.
> 다른 터미널(PNC, HJNC, HPNT, BNCT 등)·해외 기항지 일정은 포함되지 않습니다.
