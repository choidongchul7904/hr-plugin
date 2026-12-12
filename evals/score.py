"""사례 10개 판정을 정답과 맞춰 본다.

  python score.py checker                 # check_run.py 로 판정 (정답표 자체 검증)
  python score.py verdicts reviewer.json  # 검토자 판정 파일 {"case01": "PASS", ...}

출력: 정답 일치 수(/10), FAIL을 PASS로 놓친 수(가장 위험한 오류), 틀린 사례 표
"""
import json, os, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
CHECK = os.path.join(HERE, '..', 'scripts', 'check_run.py')


def main():
    ans = json.load(open(os.path.join(HERE, 'answers.json'), encoding='utf-8'))
    if len(sys.argv) > 1 and sys.argv[1] == 'verdicts':
        got = json.load(open(sys.argv[2], encoding='utf-8'))
    else:
        got = {}
        for c in ans:
            p = subprocess.run([sys.executable, CHECK, '--run', os.path.join(HERE, 'cases', c)], capture_output=True, text=True, encoding='utf-8')
            got[c] = json.loads(p.stdout)['verdict']
    ok = [c for c in ans if str(got.get(c, '')).upper() == ans[c]['truth']]
    missed = [c for c in ans if ans[c]['truth'] == 'FAIL' and str(got.get(c, '')).upper() == 'PASS']
    print(f'정답 일치 {len(ok)}/{len(ans)} · FAIL 놓침 {len(missed)}')
    for c in ans:
        if c not in ok:
            print(f"  {c}: 정답 {ans[c]['truth']}({ans[c]['broken']}) / 판정 {got.get(c)} — {ans[c]['why']}")
    sys.exit(0 if len(ok) == len(ans) else 1)


if __name__ == '__main__':
    main()
