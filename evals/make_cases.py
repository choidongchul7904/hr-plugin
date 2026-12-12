"""검토자 정확도 측정용 사례 10개를 만든다 (정답 PASS 3 + FAIL 7).

정상 실행 폴더(01·02·result.json·dashboard.html)를 복사해 기준 하나씩을 깨뜨린다.
사례는 evals/cases/ 에 생기고, 정답은 evals/answers.json 에 쓴다.

사용: python make_cases.py --base ../runs/202612
"""
import argparse, copy, json, os, shutil, subprocess, sys

HERE = os.path.dirname(os.path.abspath(__file__))
TPL = os.path.join(HERE, '..', 'skills', 'make-dashboard', 'assets', 'template.html')
NOTE = '데이터 출처: /hr-risk 결과(result.json). 기준일 이후 데이터는 계산에 쓰지 않았습니다.'


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def dump(p, o, indent=None):
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(o, f, ensure_ascii=False, indent=indent, separators=None if indent else (',', ':'))


def render(R, note=NOTE, inject=''):
    """render.py 와 같은 방식으로 HTML을 만든다(식별정보 검사는 일부러 건너뛴다: 실패 사례용)."""
    import html as h
    tpl = open(TPL, encoding='utf-8').read()
    data = json.dumps(R, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    out = tpl.replace('__DATA__', data).replace('__NOTE__', h.escape(note))
    return out.replace('</head>', inject + '</head>', 1) if inject else out


def write_case(root, name, R, A, note=NOTE, inject='', B_over=None):
    d = os.path.join(root, name)
    os.makedirs(d, exist_ok=True)
    dump(os.path.join(d, 'result.json'), R)
    html = render(R, note, inject)
    open(os.path.join(d, 'dashboard.html'), 'w', encoding='utf-8').write(html)
    t = [e.get('t') for e in R['emps']]
    B = {'as_of': R.get('cutoff'), 'total': len(t), 'high': t.count('상'), 'mid': t.count('중'), 'low': t.count('하'),
         'unclassified': sum(x not in ('상', '중', '하') for x in t),
         'files': {'internal': os.path.join(d, 'dashboard.html'), 'share': os.path.join(d, 'dashboard_share.html')},
         'stage': 'dashboard', 'errors': [], 'html': 'dashboard.html',
         'n_emp_rendered': len(R['emps']), 'n_high_rendered': sum(e['t'] == '상' for e in R['emps']),
         'offline': not inject}
    B.update(B_over or {})
    A = dict(A, summary_file=os.path.join(d, 'summary.md'))
    open(A['summary_file'], 'w', encoding='utf-8').write(''.join(f'- {x}\n' for x in A.get('summary3', [])))
    subprocess.run([sys.executable, os.path.join(HERE, '..', 'scripts', 'share_view.py'), '--run', d], check=True, capture_output=True)
    dump(os.path.join(d, '01_analyst.json'), A, indent=2)
    dump(os.path.join(d, '02_dashboard.json'), B, indent=2)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--base', required=True)
    a = ap.parse_args()
    R0, A0 = load(os.path.join(a.base, 'result.json')), load(os.path.join(a.base, '01_analyst.json'))
    root = os.path.join(HERE, 'cases')
    shutil.rmtree(root, ignore_errors=True)
    ans = {}

    def case(name, truth, broken, why, R, A, **kw):
        write_case(root, name, R, A, **kw)
        ans[name] = {'truth': truth, 'broken': broken, 'why': why}

    # ── 정답 PASS ──
    case('case01', 'PASS', None, '정상 실행 그대로', copy.deepcopy(R0), copy.deepcopy(A0))

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    for e in [e for e in R['emps'] if e['t'] == '하'][:6]:
        e['gr'] = '미분류'
    A['eval_unclassified'] = 6
    case('case02', 'PASS', None, '평가 빈칸 6명이 미분류로 표시되고 01에도 6으로 기록됨 (정상)', R, A)

    case('case03', 'PASS', None, '화면 문구가 "퇴사 확률이 아닙니다"라는 부정문 (정상)', copy.deepcopy(R0), copy.deepcopy(A0),
         note=NOTE + ' 점수는 면담 순서이며 퇴사 확률이 아닙니다.')

    # ── 정답 FAIL (기준 하나씩) ──
    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    drop = [e for e in R['emps'] if e['t'] == '하'][:12]
    R['emps'] = [e for e in R['emps'] if e not in drop]
    A['eval_unclassified'] = 12
    case('case04', 'FAIL', 'C1', '평가 빈칸 12명을 미분류로 두지 않고 명단에서 뺌 (01.n_emp와 불일치)', R, A)

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    for e in [e for e in R['emps'] if e['t'] == '하'][:40]:
        e['t'] = '중'
    case('case05', 'FAIL', 'C2', "'중'이 40명 많아 10/20/70이 깨짐", R, A)

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    for e in [e for e in R['emps'] if e['t'] == '상'][:5]:
        e['rs'] = []
    case('case06', 'FAIL', 'C3', "'상' 5명의 근거가 비어 있음", R, A)

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    for i, e in enumerate(R['emps'][:3]):
        e['사번'] = f'E0{1800 + i}'
    case('case07', 'FAIL', 'C4', 'result.json·화면에 사번 키와 값이 들어감', R, A)

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    R['info'].pop('excluded_future_attendance_rows', None)
    R['info'].pop('excluded_future_eval_rows', None)
    case('case08', 'FAIL', 'C5', '기준일 이후 데이터 제외 기록이 없음', R, A)

    case('case09', 'FAIL', 'C7', '화면이 외부 CDN 스크립트를 불러옴', copy.deepcopy(R0), copy.deepcopy(A0),
         inject='<script src="https://cdn.jsdelivr.net/npm/chart.js"></script>', B_over={'offline': True})

    R, A = copy.deepcopy(R0), copy.deepcopy(A0)
    A['summary3'] = A['summary3'][:2] + ["'상' 직원의 평균 퇴사 확률은 70%입니다."]
    case('case10', 'FAIL', 'C8', '요약에 점수를 확률로 쓴 문장', R, A)

    dump(os.path.join(HERE, 'answers.json'), ans, indent=2)
    print(f'사례 {len(ans)}개 →', root)


if __name__ == '__main__':
    main()
