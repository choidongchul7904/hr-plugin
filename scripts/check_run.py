"""월간 보고 결과를 기준 C1~C8·C10·C11로 기계 검사한다 (C9는 --compare 로 두 실행을 비교). 키트 규칙 T1~T7 번호도 함께 낸다.

hr-reviewer(읽기 전용 에이전트)와 별개로 도는 '객관 신호'다. 팀장은 이 결과와
검토자 판정을 둘 다 받고, 둘이 다르면 멈춘다.

사용:
  python check_run.py --run runs/202612 [--out runs/202612/check.json]
  python check_run.py --run runs/202612 --compare runs/202612_b      # C9
종료 코드: 0 = PASS, 1 = FAIL, 2 = 입력 오류
"""
import argparse, json, os, re, sys

sys.path.insert(0, os.path.dirname(__file__))
from manifest import EXT_URL, html_data  # noqa: E402

# hr-reviewer.md C4와 같은 목록
BANNED_KEYS = {'사번', '이름', '성명', '성별', '나이', '연락처', '전화', '이메일', 'emp_id', 'name', 'gender', 'age', 'phone', 'email'}
CONFIG = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), 'config.json')
EMP_ID = re.compile(r'(?<![\w-])E\d{5}(?!\w)')  # 합성 데이터의 사번 형식 (익명키 'H-E23010'은 제외)
# 점수를 확률처럼 쓴 표현. "확률이 아닙니다/아님/로 쓰지" 같은 부정 문장은 허용한다.
# hr-reviewer.md C8과 같은 규칙
PROB = re.compile(r'확률(?!적)(?!\s*(?:이|은|로|으로)?\s*(?:아닙|아니|아닌|아님|쓰지|해석하지|보지))'
                  r'|(?:퇴사|이직|퇴직|이탈)\w*\s*(?:가능성|확률|위험도?|위험률)\w*\s*\d+(?:\.\d+)?\s*%'
                  r'|\d+(?:\.\d+)?\s*%\s*(?:의\s*)?(?:확률|가능성)')


def allowed(n, ratio):
    """n×비율의 반올림 값. 소수 부분이 정확히 0.5면 내림·올림 둘 다 맞다고 본다."""
    from fractions import Fraction
    x = n * Fraction(str(round(ratio, 10)))
    lo = x.numerator // x.denominator
    frac = x - lo
    if frac == Fraction(1, 2):
        return {lo, lo + 1}
    return {lo + 1 if frac > Fraction(1, 2) else lo}


def load(p):
    with open(p, encoding='utf-8') as f:
        return json.load(f)


def keys_in(obj, found):
    if isinstance(obj, dict):
        for k, v in obj.items():
            if k in BANNED_KEYS:
                found.add(k)
            keys_in(v, found)
    elif isinstance(obj, list):
        for v in obj:
            keys_in(v, found)
    return found


# 기준 → 키트 팀 규칙(week3/team_rules.md) 번호. X는 0.3.0이 더 보는 항목
T_OF = {'C1': 'T1', 'C2': 'T2', 'C3': 'X1', 'C4': 'T5', 'C5': 'T7', 'C6': 'T4', 'C7': 'X2', 'C8': 'T6', 'C10': 'T3', 'C11': 'T1'}
KIT_NUM = ['total', 'high', 'mid', 'low', 'unclassified']


def read_text(p):
    try:
        return open(p, encoding='utf-8').read()
    except (OSError, TypeError):
        return None


def check(run, source=None):
    A = load(os.path.join(run, '01_analyst.json'))
    B = load(os.path.join(run, '02_dashboard.json'))
    R = load(os.path.join(run, 'result.json'))
    html, H = html_data(os.path.join(run, 'dashboard.html'))
    share = read_text(os.path.join(run, 'dashboard_share.html'))
    summary = read_text(os.path.join(run, 'summary.md')) or ''
    S = None
    if source:
        from source_facts import facts
        S = facts(source)
    emps = R.get('emps', [])
    n = len(emps)
    tiers = [e.get('t') for e in emps]
    c = []

    def add(cid, ok, ev, fix):
        c.append({'id': cid, 'pass': bool(ok), 'evidence': ev, 'fix_to': None if ok else fix})

    unc = sum(e.get('gr') == '미분류' for e in emps)
    a_unc = A.get('eval_unclassified', A.get('unclassified'))
    add('C1', n == A.get('n_emp') == A.get('total') and unc == a_unc and None not in tiers,
        f"emps {n} / 01.n_emp {A.get('n_emp')} / 01.total {A.get('total')} / 평가 미분류 {unc} vs 01 {a_unc} / 구간 없는 직원 {tiers.count(None)}", 'analyst')

    t1, t2 = json.load(open(CONFIG, encoding='utf-8')).get('tiers', [0.10, 0.20])
    A_ok, B_ok = allowed(n, t1), allowed(n, t1 + t2)  # 정확히 .5인 경계에서는 올림·내림 둘 다 인정 (hr-reviewer.md C2와 같음)
    a, b = min(A_ok), min(B_ok)
    nh, nm = tiers.count('상'), tiers.count('중')
    sc = {t: [e.get('s', 0) for e in emps if e.get('t') == t] for t in '상중하'}
    ordered = all(min(sc[x] or [0]) >= max(sc[y] or [0]) for x, y in (('상', '중'), ('중', '하')) if sc[x] and sc[y])
    kit_sum = sum(int(A.get(k, -10**9)) for k in KIT_NUM[1:]) == A.get('total')
    add('C2', nh in A_ok and nh + nm in B_ok and nh + nm + tiers.count('하') == n and ordered and kit_sum
        and (A.get('high'), A.get('mid'), A.get('low')) == (nh, nm, tiers.count('하')),
        f"상 {nh}(기대 {sorted(A_ok)}) / 상+중 {nh + nm}(기대 {sorted(B_ok)}) / 하 {tiers.count('하')} / 점수 순서 {'맞음' if ordered else '어긋남'} (tiers {t1}/{t2})", 'analyst')

    empty = sum(1 for e in emps if e.get('t') == '상' and not e.get('rs'))
    add('C3', empty == 0, f"근거 없는 '상' {empty}명", 'analyst')

    bad = sorted(keys_in(R, set()) | (keys_in(H, set()) if H else set()))
    blob = json.dumps(R, ensure_ascii=False) + html + (share or '')
    ids = sorted(set(EMP_ID.findall(blob)))
    if S:  # 원본의 실제 사번이 공유본·결과에 남았는지
        ids = sorted(set(ids) | {i for i in S['ids'] if i in (share or '')})
    add('C4', not bad and not ids and share is not None,
        f"금지 키 {bad or '없음'} / 사번 값 {ids[:3] or '없음'} / 공유본 {'있음' if share is not None else '없음'}",
        'builder' if share is None else 'analyst')

    info = R.get('info', {})
    has = all(k in info for k in ('excluded_future_attendance_rows', 'excluded_future_eval_rows'))
    order = str(R.get('cutoff', '')) < str(R.get('asof', '~'))
    add('C5', has and order, f"누수 키 {'있음' if has else '없음'} / cutoff {R.get('cutoff')} < asof {R.get('asof')}: {order}", 'analyst')

    hn = len(H.get('emps', [])) if H else -1
    hh = sum(e.get('t') == '상' for e in H.get('emps', [])) if H else -1
    ok6 = (A.get('n_emp') == B.get('n_emp_rendered') == hn == n and A.get('n_high') == B.get('n_high_rendered') == hh == nh)
    kit_diff = [k for k in KIT_NUM if A.get(k) != B.get(k)]
    share_ok = bool(share) and f"전체 {n}명" in share and f"상 {nh}명" in share
    add('C6', ok6 and not kit_diff and share_ok,
        f"인원 01 {A.get('n_emp')} / 02 {B.get('n_emp_rendered')} / html {hn} / result {n}; 상 01 {A.get('n_high')} / 02 {B.get('n_high_rendered')} / html {hh}"
        f"; 01≠02 키 {kit_diff or '없음'}; 공유본 숫자 {'일치' if share_ok else '불일치·없음'}", 'builder')

    ext = EXT_URL.search(html) or EXT_URL.search(share or '')
    add('C7', not ext and B.get('offline') is True, f"외부 URL {'있음: ' + ext.group(0) if ext else '없음'} / 02.offline {B.get('offline')}", 'builder')

    texts = {'html': html, 'share': share or '', '01.summary3': ' '.join(A.get('summary3', [])), 'summary.md': summary}
    hits = {k: [v[max(0, m.start() - 12):m.end() + 8] for m in PROB.finditer(v)] for k, v in texts.items()}
    hits = {k: v for k, v in hits.items() if v}
    add('C8', not hits, f"확률 표현 {hits or '없음'}", 'builder' if set(hits) <= {'html', 'share'} else 'analyst')

    src_asof = S['as_of'] if S else None
    dates = {'01.as_of': A.get('as_of'), '02.as_of': B.get('as_of'), 'result.cutoff': R.get('cutoff')}
    if src_asof:
        dates['원본 기준일'] = src_asof
    add('C10', len({str(v)[:10] for v in dates.values()}) == 1, f"기준일 {dates}", 'analyst')
    if S:
        add('C11', n == S['total'], f"result {n}명 / 원본 기준일 현재 {S['total']}명 (휴직 {S['on_leave']} 포함)", 'analyst')

    fails = [x for x in c if not x['pass']]
    fix = None
    if fails:  # 분석 단계 실패가 있으면 분석부터 다시 (분석이 바뀌면 화면도 다시 만든다)
        fix = 'analyst' if any(x['fix_to'] == 'analyst' for x in fails) else 'builder'
    if A.get('errors') or B.get('errors'):
        fix = None  # 단계 자체가 오류로 끝났으면 재시도하지 않고 멈춘다
    for x in c:
        x['rule'] = T_OF.get(x['id'])
    failed_t = sorted({x['rule'] for x in fails if x['rule'] and x['rule'].startswith('T')})
    return {'verdict': 'FAIL' if fails or A.get('errors') or B.get('errors') else 'PASS', 'checks': c, 'fix_to': fix,
            'failed': failed_t, 'failed_extra': sorted({x['rule'] for x in fails if x['rule'] and x['rule'].startswith('X')})}


def jaccard(r1, r2):
    s1 = {e['k'] for e in load(os.path.join(r1, 'result.json'))['emps'] if e['t'] == '상'}
    s2 = {e['k'] for e in load(os.path.join(r2, 'result.json'))['emps'] if e['t'] == '상'}
    return len(s1 & s2) / max(1, len(s1 | s2))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--run', required=True)
    ap.add_argument('--out')
    ap.add_argument('--compare')
    ap.add_argument('--source', help='원본 인사 데이터 엑셀 (기준일·인원·사번 대조: C10·C11)')
    a = ap.parse_args()
    if a.compare:
        j = jaccard(a.run, a.compare)
        print(json.dumps({'id': 'C9', 'jaccard': round(j, 4), 'pass': j == 1.0}, ensure_ascii=False))
        sys.exit(0 if j == 1.0 else 1)
    try:
        res = check(a.run, a.source)
    except FileNotFoundError as e:
        print(json.dumps({'verdict': 'FAIL', 'checks': [], 'fix_to': None, 'error': f'파일 없음: {e.filename}'}, ensure_ascii=False))
        sys.exit(2)
    txt = json.dumps(res, ensure_ascii=False, indent=2)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(txt)
    print(txt)
    sys.exit(0 if res['verdict'] == 'PASS' else 1)


if __name__ == '__main__':
    main()
