"""모든 기계 검사를 한 번에 돌린다. 하나라도 실패하면 exit 1.

  1. 정적 검사 (test_static.py)
  2. 공유 가드 훅 (test_hook.py)
  3. 팀장 상태 전이 전수 검증 (verify_states.py)
  4. 검사기 정답표 확인 (evals/score.py checker) — evals/cases 가 있을 때만
"""
import os, subprocess, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEPS = [('정적 검사', ['tests/test_static.py']), ('공유 가드 훅', ['tests/test_hook.py']),
         ('상태 전이', ['tests/verify_states.py'])]
HAS_CASES = os.path.isdir(os.path.join(ROOT, 'evals', 'cases'))
if HAS_CASES:
    STEPS.append(('사례 10개 검사기', ['evals/score.py', 'checker']))
else:
    print('[SKIP] 사례 10개 검사기: evals/cases 없음. 먼저 `python evals/make_cases.py --base runs/YYYYMM` (정상 실행 결과 필요)')

bad = 0
for name, args in STEPS:
    p = subprocess.run([sys.executable] + args, cwd=ROOT, capture_output=True, text=True, encoding='utf-8')
    first = (p.stdout.strip().splitlines() or [''])[0]
    print(f"[{'PASS' if p.returncode == 0 else 'FAIL'}] {name}: {first}")
    if p.returncode:
        bad += 1
        print(p.stdout[-1500:], p.stderr[-800:])
print('전체:', ('PASS' if HAS_CASES else 'PASS (사례 검사 SKIP)') if not bad else f'FAIL {bad}건')
sys.exit(1 if bad else 0)
