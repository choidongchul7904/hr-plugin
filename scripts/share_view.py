"""공유용 화면(dashboard_share.html)을 만든다: 부서별·등급별 인원만 담고 개인 행(익명키 포함)은 넣지 않는다.

내부용 dashboard.html은 HR 담당자용(익명키·근거 포함)이고, 전 직원·임원 공유는 이 파일만 쓴다(T5).
숫자는 result.json 의 등급을 그대로 센다. 다시 계산하지 않는다(T4).

사용: python share_view.py --run <결과 폴더>
"""
import argparse, html, json, os
from collections import Counter, defaultdict

PAGE = """<!doctype html><html lang="ko"><head><meta charset="utf-8"><title>HR 이탈 위험 검토 (공유용)</title>
<style>body{{font-family:'Malgun Gothic',sans-serif;margin:24px;color:#222}}table{{border-collapse:collapse}}td,th{{border:1px solid #ccc;padding:4px 10px;text-align:right}}th:first-child,td:first-child{{text-align:left}}.note{{color:#555}}</style>
</head><body>
<h1>HR 이탈 위험 검토 · 기준일 {as_of}</h1>
<p>전체 {total}명 · 상 {high}명 · 중 {mid}명 · 하 {low}명 · 미분류 {unc}명</p>
<p class="note">점수는 먼저 확인할 순서이며 확률이 아닙니다. 개인별 명단은 HR 내부 화면에만 있습니다.</p>
<table><tr><th>부서</th><th>인원</th><th>상</th><th>중</th><th>하</th></tr>{rows}</table>
</body></html>"""


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    a = ap.parse_args()
    R = json.load(open(os.path.join(a.run, 'result.json'), encoding='utf-8'))
    emps = R['emps']
    c = Counter(e.get('t') for e in emps)
    by = defaultdict(Counter)
    for e in emps:
        by[e.get('dp', '-')][e.get('t')] += 1
    rows = ''.join(f"<tr><td>{html.escape(str(d))}</td><td>{sum(v.values())}</td><td>{v['상']}</td><td>{v['중']}</td><td>{v['하']}</td></tr>"
                   for d, v in sorted(by.items(), key=lambda kv: -kv[1]['상']))
    unc = sum(1 for e in emps if e.get('t') not in ('상', '중', '하'))
    out = os.path.join(a.run, 'dashboard_share.html')
    open(out, 'w', encoding='utf-8').write(PAGE.format(as_of=R['cutoff'], total=len(emps), high=c['상'], mid=c['중'], low=c['하'], unc=unc, rows=rows))
    print('저장:', out, f"(부서 {len(by)}개, 개인 행 없음)")


if __name__ == '__main__':
    main()
