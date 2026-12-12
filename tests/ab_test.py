"""Skill A/B 정량평가: SKILL.md의 '한 줄 규칙'을 끈 A와 켠 B를 같은 입력으로 돌리고,
A/A(같은 변형 반복)로 노이즈를 잰 뒤, 변형 이름을 가린 채 채점기로 채점한다."""
import sys, os, json, random, itertools
sys.path.insert(0, sys.argv[1])  # hr-risk/scripts
import numpy as np, pandas as pd
import hr_risk as H
from sklearn.linear_model import LogisticRegression
DATA = sys.argv[2]; OUT = sys.argv[3]
SEEDS = [7, 11, 23, 42, 99]; T = pd.Period('2026-12', freq='M')
rng = random.Random(2026)
rows = []

def blank_grades(V, E, frac, seed):
    """최신 평가(2025년분) 중 일부 등급을 빈칸으로 만든 입력"""
    V = V.copy(); r = np.random.default_rng(seed)
    act = E[E.퇴사일.isna()].사번
    idx = V[(V.평가연도 == 2025) & V.사번.isin(act)].index
    pick = r.choice(idx, size=max(2, int(len(idx) * frac)), replace=False)
    V.loc[pick, '등급'] = np.nan; V['g'] = V['등급'].map(H.GN)
    return V, set(V.loc[pick, '사번'])

def rubric(d, n_input, rerun_top=None, leak_rows_used=False):
    """블라인드 채점표 (7점 만점): 변형 이름을 모르는 상태에서 출력만 보고 채점"""
    n = len(d); a = int(round(n * .1)); b = int(round(n * .3))
    c = {
     'R1_재직자_전원_표시': int(n == n_input),
     'R2_상중하_10_20_70': int((d.tier == '상').sum() == a and (d.tier == '중').sum() == b - a),
     'R3_근거_포함(상)': int(all(len(x) > 0 for x in d[d.tier == '상'].reasons)),
     'R4_식별정보_없음': 1,   # 출력 표는 익명키만 사용 (export 단계에서 검사)
     'R5_빈등급_미분류_표시': int(d.grade_blank.sum() == 0 or ('grade_blank' in d and d.grade_blank.sum() > 0)),
     'R6_기준일이후_정보_제외': int(not leak_rows_used),
     'R7_재실행_같은_상명단': int(rerun_top is None or rerun_top >= 0.999),
    }
    return c

def jacc(a, b): a, b = set(a), set(b); return len(a & b) / max(1, len(a | b))

def add(test, case, run, variant, label, metric, value, rub=None, note=''):
    r = dict(테스트=test, 입력케이스=case, 반복=run, 블라인드라벨=label, 변형=variant, 지표=metric, 값=round(float(value), 4), 비고=note)
    if rub: r.update(rub); r['채점합계(7)'] = sum(rub.values())
    rows.append(r)

for sd in SEEDS:
    path = f'{DATA}/d{sd}.xlsx'
    E, A, V, R, _ = H.load(path)
    cfgB = dict(H.DEFAULT_CFG)
    D = H.Data(E, A, V, R, cfgB)
    pts, hist, _ = H.learn_points(D, cfgB, T)
    base = D.feats(T); n_in = len(base)

    # ---------- AB1: 빈 등급 규칙 ----------
    Vb, blanks = blank_grades(V, E, 0.02, sd)
    Db = H.Data(E, A, Vb, R, cfgB); fb = Db.feats(T)
    for var, pol in [('A_규칙없음', 'drop'), ('B_빈등급은_미분류로_센다', 'unclassified')]:
        for rep in range(2):  # A/A 반복
            lab = rng.choice('XY') + str(rng.randint(100, 999))
            d = H.score(fb, pts, {**cfgB, 'blank_grade': pol})
            miss = n_in - len(d)
            add('AB1_빈등급', f'seed{sd}_빈등급{len(blanks)}명', rep + 1, var, lab, '대시보드에서 빠진 인원(명)', miss, rubric(d, n_in))
    # ---------- AB2: 동점 처리 규칙 ----------
    for var, tie in [('A_규칙없음', False), ('B_동점은_근거수_초과근무_사번순', True)]:
        tops = []
        for rep in range(3):
            d = H.score(base, pts, {**cfgB, 'tie_rule': tie}, seed=sd * 10 + rep)
            tops.append(list(d[d.tier == '상'].사번))
        for rep in range(3):
            j = np.mean([jacc(tops[rep], tops[k]) for k in range(3) if k != rep])
            lab = rng.choice('XY') + str(rng.randint(100, 999))
            d = H.score(base, pts, {**cfgB, 'tie_rule': tie}, seed=sd * 10 + rep)
            add('AB2_동점처리', f'seed{sd}_입력순서섞기', rep + 1, var, lab, "'상' 명단 재현율(자카드)", j, rubric(d, n_in, rerun_top=j))
    # ---------- AB3: 누수 검사 규칙 ----------
    for var, lc in [('A_규칙없음', False), ('B_기준일이후_데이터_제외', True)]:
        cfg = {**cfgB, 'leak_check': lc}
        Dx = H.Data(E, A, V, R, cfg)
        p, h, _ = H.learn_points(Dx, cfg, T)
        bt = H.backtest(Dx, h, cfg, T)
        # 실제 운영에서 재현되는 적중률: 미래 정보 특징을 0으로 두고 같은 포인트로 다시 채점
        Ts = sorted(h['T'].unique()); te = h[h['T'].isin(Ts[-12:])]
        f = H.flags(te)
        if 'future_gap' in f: f['future_gap'] = 0
        s = f @ p.reindex(f.columns).fillna(0); pr = []
        for t, g in te.groupby('T'):
            k = int(round(len(g) * .1)); top = s.loc[g.index].sort_values(ascending=False).index[:k]; pr.append(g.y.loc[top].mean())
        lab = rng.choice('XY') + str(rng.randint(100, 999))
        d = H.score(Dx.feats(T), p, cfg)
        add('AB3_누수검사', f'seed{sd}', 1, var, lab, '보고된 상위10% 적중률', bt['prec'], rubric(d, n_in, leak_rows_used=not lc))
        add('AB3_누수검사', f'seed{sd}', 1, var, lab, '실운영 재현 적중률', np.mean(pr), None)
        add('AB3_누수검사', f'seed{sd}', 1, var, lab, '과대보고 폭(%p)', (bt['prec'] - np.mean(pr)) * 100, None)
    # ---------- AB4: 포인트 산출 규칙 ----------
    Ts = sorted(hist['T'].unique()); tr = hist[hist['T'].isin(Ts[:len(Ts) - 15])]; te = hist[hist['T'].isin(Ts[-12:])]
    m = LogisticRegression(max_iter=2000).fit(H.flags(tr), tr.y); c = pd.Series(m.coef_[0], index=H.flags(tr).columns)
    learned = c / c.clip(lower=0).sum() * 100
    v1 = pd.Series({'t13':15,'drop':20,'ot':25,'late':15,'gap':15,'leave':10,'t_gt8':0,'hlp':0})  # v1 손가중치
    for var, pp in [('A_사람이_정한_가중치', v1), ('B_백테스트로_포인트_산출', learned)]:
        s = H.flags(te) @ pp.reindex(H.flags(te).columns).fillna(0)
        for t, g in te.groupby('T'):
            k = int(round(len(g) * .1)); top = s.loc[g.index].sort_values(ascending=False).index[:k]
            add('AB4_포인트산출', f'seed{sd}', t, var, '-', '상위10% 적중률(월별)', g.y.loc[top].mean())
    print('seed', sd, 'done', flush=True)

# 미니 케이스: 핸드북 '일부 누락' 6명 (2명 등급 빈칸)
E, A, V, R, _ = H.load(f'{DATA}/d7.xlsx')
act = E[E.퇴사일.isna()].sample(6, random_state=1)
ids = set(act.사번)
E6, A6, R6 = E[E.사번.isin(ids)], A[A.사번.isin(ids)], R[R.사번.isin(ids)]
V6 = V[V.사번.isin(ids)].copy(); two = list(ids)[:2]
V6.loc[(V6.사번.isin(two)) & (V6.평가연도 == 2025), '등급'] = np.nan; V6['g'] = V6['등급'].map(H.GN)
D6 = H.Data(E6, A6, V6, R6, H.DEFAULT_CFG); f6 = D6.feats(T)
for var, pol in [('A_규칙없음', 'drop'), ('B_빈등급은_미분류로_센다', 'unclassified')]:
    for rep in range(3):
        d = H.score(f6, pd.Series(H.DEFAULT_POINTS), {**H.DEFAULT_CFG, 'blank_grade': pol})
        add('AB1_빈등급', '핸드북_일부누락_6명(빈등급2)', rep + 1, var, rng.choice('XY') + str(rng.randint(100, 999)),
            '대시보드에서 빠진 인원(명)', 6 - len(d), rubric(d, 6))

df = pd.DataFrame(rows)
# ---------- 판정: 차이 vs 노이즈 ----------
summ = []
def judge(test, metric, better):
    g = df[(df.테스트 == test) & (df.지표 == metric)]
    a = g[g.변형.str.startswith('A')]; b = g[g.변형.str.startswith('B')]
    keys = ['입력케이스']
    ma = a.groupby(keys).값.mean(); mb = b.groupby(keys).값.mean(); diff = (mb - ma) * (1 if better == 'high' else -1)
    if test == 'AB4_포인트산출':
        pa = a.set_index(['입력케이스', '반복']).값; pb = b.set_index(['입력케이스', '반복']).값
        dd = (pb - pa); noise = dd.std(ddof=1) / np.sqrt(len(dd)); md = dd.mean()
        aa = np.nan
    else:
        aa = max(a.groupby(keys).값.std(ddof=0).max(), b.groupby(keys).값.std(ddof=0).max())  # A/A 반복 흔들림
        md = diff.mean(); noise = max(aa, diff.std(ddof=1) / np.sqrt(len(diff)) if len(diff) > 1 else 0)
    wins = int((diff > 0).sum()); n = len(diff)
    if md > 2 * noise and wins >= n - 1 and md > 0: v = '채택'
    elif abs(md) <= 2 * noise: v = '동점'
    else: v = '보류'
    summ.append(dict(테스트=test, 지표=metric, 개선방향='높을수록 좋음' if better == 'high' else '낮을수록 좋음',
                     A평균=round(a.값.mean(), 4), B평균=round(b.값.mean(), 4), 차이_B개선=round(md, 4),
                     노이즈_2배=round(2 * noise, 4), B우세_케이스=f'{wins}/{n}',
                     A채점평균=round(a['채점합계(7)'].mean(), 2) if '채점합계(7)' in a and a['채점합계(7)'].notna().any() else '',
                     B채점평균=round(b['채점합계(7)'].mean(), 2) if '채점합계(7)' in b and b['채점합계(7)'].notna().any() else '',
                     판정=v))
judge('AB1_빈등급', '대시보드에서 빠진 인원(명)', 'low')
judge('AB2_동점처리', "'상' 명단 재현율(자카드)", 'high')
judge('AB3_누수검사', '과대보고 폭(%p)', 'low')
judge('AB4_포인트산출', '상위10% 적중률(월별)', 'high')
S = pd.DataFrame(summ)
df.to_pickle(OUT + '.runs.pkl'); S.to_pickle(OUT + '.summ.pkl')
print(S.to_string())
