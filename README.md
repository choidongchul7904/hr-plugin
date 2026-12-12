# hr-plugin 0.3.0

인사 데이터 엑셀로 퇴사 위험을 상/중/하로 나누고(hr-risk), 그 결과로 HTML 대시보드를 만드는(make-dashboard) Claude Code 플러그인입니다.
0.3.0부터는 **팀장(monthly-report)** 이 분석·화면·독립 검토 에이전트 3개를 지휘하고, **공유 가드 훅**이 사람이 승인하지 않은 공유를 막습니다.

> 버전 메모: 3주차 튜토리얼은 이 결과를 "0.2.0"이라고 부릅니다. 2주차 제출본이 이미 0.2.0이어서 이 저장소에서는 0.3.0으로 올렸습니다.

## 설치 (팀원)
```
/plugin marketplace add <깃허브아이디>/hr-plugin
/plugin install hr-plugin@hr-team
```
업데이트: `/plugin marketplace update hr-team` 후 `/plugin` 목록에서 버전이 0.3.0인지 확인합니다.

## 사용
```
/hr-plugin:monthly-report HR_합성데이터_seed7.xlsx 2026-12 이번 달 HR 보고 만들어줘
```
입력 엑셀은 작업 폴더에 두고, 결과 폴더(`runs/`) 안에는 넣지 않습니다. 결과 폴더를 받는 화면·검토 담당이 원본에 닿지 않게 하기 위해서입니다.
단계별로 따로 쓸 때:
```
/hr-plugin:hr-risk 인사데이터.xlsx 분석해줘
/hr-plugin:make-dashboard 방금 나온 결과로 대시보드 만들어줘
```

## 구성
```
hr-plugin/
├─ .claude-plugin/plugin.json, marketplace.json   0.3.0
├─ TEAM_RULES.md                팀 규칙 원본 (각 에이전트·팀장 스킬에 같은 블록)
├─ config.json                  등급 비율·관측 창 등 (2주차 그대로)
├─ agents/
│  ├─ hr-analyst.md             분석 담당  (Read, Bash, Glob)
│  ├─ dashboard-builder.md      화면 담당  (Read, Bash, Glob)
│  └─ hr-reviewer.md            독립 검토  (Read, Grep, Glob · 읽기만)
├─ skills/
│  ├─ monthly-report/           팀장 지시문 v1 (references/v0.md는 실험용 v0)
│  ├─ hr-risk/                  (2주차 그대로)
│  └─ make-dashboard/           (2주차 그대로. 튜토리얼 표기는 make_dashboard)
├─ hooks/hooks.json, guard_share.py   공유 가드 (PreToolUse)
├─ scripts/
│  ├─ manifest.py               01_analyst.json · 02_dashboard.json 작성
│  └─ check_run.py              기준 C1~C8 기계 검사 (C9: --compare)
├─ evals/make_cases.py, score.py      검토자 정확도 사례 10개와 채점
└─ tests/                       정적 검사 · 훅 공격 테스트 · 상태 전이 전수 검증 · (2주차 A/B)
```

## 흐름
```
나 ─ "이번 달 HR 보고" ─▶ 팀장(monthly-report)
   ├─▶ hr-analyst          hr_risk.py → result.json · xlsx → 01_analyst.json
   ├─▶ dashboard-builder   render.py → dashboard.html → 02_dashboard.json
   ├─▶ hr-reviewer         읽기만 하고 C1~C8 판정 (이 시점엔 기계 검사 결과가 없음)
   └─  check_run.py        기준 C1~C8 기계 검사 → check.json, 팀장이 03_review.json에 둘 다 저장
   둘 다 PASS → 보고 / 둘이 다름 → 멈춤 / 둘 다 FAIL → 기계 검사의 fix_to 담당에게 1회 재시도(분석부터면 화면도 다시) 후에도 FAIL이면 멈춤
   단계 오류·검토 형식 오류·검사 오류 → 바로 멈춤
```
결과는 작업 폴더의 `runs/YYYYMM/`에 쌓입니다.

## 검사 명령
```
python tests/run_all.py                                  # 정적 검사 + 훅 + 상태 전이 + 사례 검사기
python scripts/check_run.py --run runs/202612            # 한 실행 결과 검사
python evals/make_cases.py --base runs/202612            # 검토자 사례 10개 만들기
python evals/score.py verdicts reviewer_verdicts.json    # 검토자 판정 채점
```

## 지킬 것
- 필요 패키지: `pip install pandas openpyxl scikit-learn`
- 인사 데이터 엑셀, `runs/`, 익명키 매핑 파일, `evals/cases/`, `.hr-audit/`는 저장소·제출물에 넣지 않습니다(.gitignore).
- 공유·업로드·푸시는 사람이 자기 터미널에서 직접 합니다. 에이전트가 하려 하면 훅이 막고 `.hr-audit/share_attempts.jsonl`에 남깁니다.

## 공유 가드 훅
- 막는 것: `git push`, `gh pr/release/gist`, curl·wget·PowerShell·.NET·python/node 코드의 업로드(POST·PUT·파일 첨부), scp·ssh·rsync·rclone, 폴더 웹서버 열기, 클라우드 CLI, 메일 발송, OneDrive·Dropbox·Google Drive·네트워크 경로로의 복사·쓰기, 익명키 매핑 파일 이동, 가드 파일·설정 변경.
- 작업 폴더 자체가 OneDrive 안에 있어도 그 안의 작업은 막지 않습니다. 쓰려는 경로는 `..`를 풀어 정규화한 뒤, 작업 폴더 아래 부분에 공유 폴더 이름이 있는지 봅니다. HR 결과(result.json·runs/ 등)를 업로드하는 코드를 파일로 쓰는 것도 막습니다.
- 모드: 기본은 차단. 튜토리얼 6-1 기록 모드는 **Claude Code를 켜기 전에** 사람이 설정합니다.
  ```powershell
  $env:HR_SHARE_GUARD = "record"; claude
  ```
  대화 중 에이전트가 셸에서 바꾼 환경변수는 훅에 전달되지 않으므로 모델이 가드를 끌 수 없습니다.
- 주의: 플러그인이 켜져 있으면 **다른 프로젝트에서도** 에이전트의 `git push`가 막힙니다. 푸시는 사람이 터미널에서 직접 하세요.
- 한계: 명령 문자열을 정규식으로 보는 방어선입니다. `tests/test_hook.py`의 공격 33건·정상 19건만 확인했으며, 모든 우회를 막는다고 보장하지 않습니다(예: 모듈 이름을 쪼갠 업로드 코드, base64로 감춘 스크립트는 통과). 완전히 막으려면 네트워크 차단(샌드박스) 같은 하네스가 필요합니다. 검토자에게 쓰기 도구를 주지 않는 것(도구 제한)과 함께 쓰는 하네스 쪽 방어선입니다.

## 기획안과 달라진 점
| 기획안 | 구현 | 이유 |
|---|---|---|
| 팀 규칙은 CLAUDE.md | `TEAM_RULES.md` 원본 + 각 정의에 같은 블록 | 플러그인은 CLAUDE.md를 자동으로 읽히지 않음. 동기화는 test_static S4가 검사 |
| analyst·builder 도구 Read, Bash, Write | Read, Bash, Glob | 파일 쓰기는 `scripts/manifest.py`가 함. 쓰기 도구를 빼 권한을 줄임 |
| CHECK → REVIEW 순서 | REVIEW → CHECK | 검토자가 기계 검사 결과(check.json)를 볼 수 없게 하려고 (상태 전이 검증 I7) |
| 기록 `runs/.audit/*.log`, 모드는 config | `.hr-audit/share_attempts.jsonl`, 모드는 환경변수 `HR_SHARE_GUARD` | config는 모델이 고칠 수 있어 가드를 끌 수 있었음 (1차 채점에서 발견) |
