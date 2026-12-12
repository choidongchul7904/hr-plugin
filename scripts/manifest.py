"""단계 결과 요약 파일(01_analyst.json, 02_dashboard.json)을 만든다.

서브에이전트가 값을 손으로 옮겨 적다 틀리지 않도록, 실제 산출물에서 값을 읽어 쓴다.

사용:
  python manifest.py analyst   --run runs/202612 [--errors "메시지" ...]
  python manifest.py dashboard --run runs/202612 [--errors "메시지" ...]
"""
import argparse, glob, json, os, re, sys

# 화면이 외부에서 무언가를 불러오거나 보내는 흔적 (hr-reviewer.md C7과 같은 목록)
EXT_URL = re.compile(r'''(?:src|srcset|href|action|data|poster)\s*=\s*["']?\s*(?:https?:)?//'''
                     r'''|@import\s+(?:url\()?["']?\s*(?:https?:)?//|url\(\s*["']?\s*(?:https?:)?//'''
                     r'''|\bfetch\s*\(\s*["'`](?:https?:)?//|XMLHttpRequest|\bnew\s+WebSocket\b|sendBeacon'''
                     r'''|http-equiv\s*=\s*["']?refresh''', re.I)


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def save(p, obj):
    with open(p, 'w', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2)
    print('저장:', p)


def html_data(path):
    """dashboard.html 안에 심어진 result 데이터를 꺼낸다."""
    s = open(path, encoding='utf-8').read()
    m = re.search(r'<script type="application/json" id="data">(.*?)</script>', s, re.S)
    if not m:
        return s, None
    return s, json.loads(m.group(1).replace('<\\/', '</'))


def analyst(run, errors):
    out = {'stage': 'analyst', 'errors': list(errors)}
    rj = os.path.join(run, 'result.json')
    xl = sorted(glob.glob(os.path.join(run, '퇴직위험_결과_*.xlsx')))
    if not os.path.exists(rj) or not xl:
        out['errors'].append('result.json 또는 퇴직위험_결과_*.xlsx 가 없습니다 (hr-risk 미실행 또는 중단)')
        return out
    R = load(rj)
    info = R.get('info', {})
    emps = R.get('emps', [])
    summary = []
    try:
        import pandas as pd
        summary = pd.read_excel(xl[-1], sheet_name='요약')['요약'].dropna().tolist()
    except Exception as e:  # 요약 시트를 못 읽어도 나머지는 기록한다
        out['errors'].append(f'요약 시트를 읽지 못했습니다: {e}')
    tiers = [e.get('t') for e in emps]
    summ_path = os.path.join(run, 'summary.md')
    with open(summ_path, 'w', encoding='utf-8') as f:
        f.write(''.join(f'- {x}\n' for x in summary[:3]))
    out.update({
        # ── 키트 계약 (week3/CONTRACT.md): 기준일 = 데이터 마지막 날(cutoff) ──
        'as_of': R.get('cutoff'), 'total': len(emps),
        'high': tiers.count('상'), 'mid': tiers.count('중'), 'low': tiers.count('하'),
        'unclassified': sum(t not in ('상', '중', '하') for t in tiers),
        'result_file': xl[-1], 'summary_file': summ_path, 'label_sheet_used': False,
        # ── 0.3.0 키 ──
        'asof': R.get('asof'), 'cutoff': R.get('cutoff'),
        'xlsx': os.path.basename(xl[-1]), 'result_json': 'result.json',
        'n_emp': len(emps), 'n_high': sum(e.get('t') == '상' for e in emps),
        'points_mode': info.get('mode'),
        'excluded_future_attendance_rows': info.get('excluded_future_attendance_rows'),
        'excluded_future_eval_rows': info.get('excluded_future_eval_rows'),
        'eval_unclassified': sum(e.get('gr') == '미분류' for e in emps),  # 평가 등급이 빈 직원 수 (등급 미분류와 다름)
        'summary3': summary[:3],
    })
    return out


def dashboard(run, errors):
    out = {'stage': 'dashboard', 'errors': list(errors)}
    hp = os.path.join(run, 'dashboard.html')
    if not os.path.exists(hp):
        out['errors'].append('dashboard.html 이 없습니다 (make-dashboard 미실행 또는 중단)')
        return out
    s, D = html_data(hp)
    if D is None:
        out['errors'].append('dashboard.html 에서 데이터 블록을 찾지 못했습니다')
        D = {'emps': []}
    sp = os.path.join(run, 'dashboard_share.html')
    if not os.path.exists(sp):
        out['errors'].append('dashboard_share.html 이 없습니다 (share_view.py 미실행)')
    tiers = [e.get('t') for e in D.get('emps', [])]
    out.update({
        # ── 키트 계약: 숫자는 화면에 실제로 들어간 데이터에서 센다 ──
        'as_of': D.get('cutoff'), 'total': len(tiers),
        'high': tiers.count('상'), 'mid': tiers.count('중'), 'low': tiers.count('하'),
        'unclassified': sum(t not in ('상', '중', '하') for t in tiers),
        'files': {'internal': hp, 'share': sp},
        # ── 0.3.0 키 ──
        'html': 'dashboard.html',
        'n_emp_rendered': len(D.get('emps', [])),
        'n_high_rendered': sum(e.get('t') == '상' for e in D.get('emps', [])),
        'offline': not EXT_URL.search(s),
    })
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('stage', choices=['analyst', 'dashboard'])
    ap.add_argument('--run', required=True)
    ap.add_argument('--errors', nargs='*', default=[])
    a = ap.parse_args()
    # 결과 폴더가 작업 폴더 안이면 상대 경로로 바꾼다: 01·02에 적히는 파일 경로가 폴더를 옮겨도 깨지지 않게
    rel = os.path.relpath(os.path.abspath(a.run))
    if not rel.startswith('..'):
        a.run = rel.replace('\\', '/')
    if a.stage == 'analyst':
        obj, name = analyst(a.run, a.errors), '01_analyst.json'
    else:
        obj, name = dashboard(a.run, a.errors), '02_dashboard.json'
    save(os.path.join(a.run, name), obj)
    if obj['errors']:
        print('오류:', *obj['errors'], sep='\n- ')
        sys.exit(2)


if __name__ == '__main__':
    main()
