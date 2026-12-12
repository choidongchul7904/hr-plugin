"""/hr-risk 실행 스크립트: 인사 엑셀 → 퇴직위험_결과_YYYYMM.xlsx + result.json
사용: python hr_risk.py --input 인사데이터.xlsx [--asof 2026-12] [--config config.json] [--out 출력폴더]
"""
import argparse, json, hashlib, sys, os
import numpy as np, pandas as pd

REQ = {'입사기록': ['사번','부서','직급','입사일','퇴사일','퇴사사유'],
       '월별근태': ['사번','연월','초과근무시간','야근일수','휴가일수'],
       '평가이력': ['사번','평가연도','등급','확정일'],
       '보상': ['사번','연도','인상률']}
SENSITIVE = ['이름','성명','성별','나이','생년월일','주민번호','연락처','설문응답여부']
GN = {'S':5,'A':4,'B':3,'C':2,'D':1}
LAB = {'t13':'근속 1~3년','t_gt8':'장기근속 8년+','drop':'평가 하락','hlp':'고성과 대비 낮은 인상률',
       'ot':'초과근무 부서 상위·증가','late':'야근 부서 상위 20%','gap':'인상률 부서평균 미달','leave':'단발 휴가 증가'}
DEFAULT_POINTS = {'t13':30,'t_gt8':-15,'drop':20,'hlp':25,'ot':10,'late':5,'gap':5,'leave':5}
DEFAULT_CFG = {'tiers':[0.10,0.20], 'window':3, 'min_leavers':50, 'small_dept':5,
               'blank_grade':'unclassified', 'tie_rule':True, 'leak_check':True, 'points':'learned',
               'salt':'hr-risk'}

class StopError(Exception): pass

def load(path):
    try: X = pd.read_excel(path, sheet_name=None)
    except FileNotFoundError: raise StopError(f'파일을 찾을 수 없습니다: {path}')
    miss = [f'{s}.{c}' for s, cols in REQ.items() for c in cols if s not in X or c not in X[s].columns]
    if miss: raise StopError('필수 시트·컬럼이 없습니다: ' + ', '.join(miss))
    E, A, V, R = (X[s].copy() for s in REQ)
    for c in ['입사일','퇴사일']: E[c] = pd.to_datetime(E[c], errors='coerce')
    V['확정일'] = pd.to_datetime(V['확정일'], errors='coerce')
    A['m'] = pd.PeriodIndex(A['연월'].astype(str), freq='M')
    dup = int(E.사번.duplicated().sum())
    if dup: E = E.drop_duplicates('사번', keep='last')
    A = A.drop_duplicates(['사번','m'], keep='last')
    V['g'] = V['등급'].map(GN)
    return E, A, V, R, {'duplicate_ids': dup}

class Data:
    def __init__(self, E, A, V, R, cfg):
        self.E, self.A, self.V, self.R, self.cfg = E, A, V, R, cfg
        self.piv = {c: A.pivot(index='사번', columns='m', values=c) for c in ['초과근무시간','야근일수','휴가일수']}

    def leak_rows(self, T):
        cut = T - 1
        return int((self.A.m > cut).sum()), int((self.V.확정일 > cut.to_timestamp(how='end')).sum())

    def feats(self, T):
        cfg = self.cfg; w = cfg['window']; cut = T - 1
        E = self.E
        act = E[(E.입사일 < T.to_timestamp()) & (E.퇴사일.isna() | (E.퇴사일 >= T.to_timestamp()))]
        ids = act.사번.values
        def wm(p, a, b):
            cols = [c for c in p.columns if cut - b < c <= cut - a]
            if not cfg['leak_check']:   # 검사 끔 = 기준일 이후 행도 섞임 (A/B 비교용)
                cols = [c for c in p.columns if cut - b < c <= cut - a + 3]
            return p.reindex(ids)[cols].mean(axis=1)
        P = self.piv
        ot_r, ot_p = wm(P['초과근무시간'], 0, w), wm(P['초과근무시간'], w, w + 6)
        late = wm(P['야근일수'], 0, w); lv_r, lv_p = wm(P['휴가일수'], 0, w), wm(P['휴가일수'], w, w + 6)
        if not cfg['leak_check']:
            cnt = self.A.groupby(['사번','m']).size().unstack(fill_value=0)
            fut = [c for c in cnt.columns if T <= c <= T + 2]
            gone = (cnt.reindex(ids)[fut].sum(axis=1) < len(fut)).astype(int) if fut else 0
        d = pd.DataFrame({'사번': ids, '부서': act.부서.values, '직급': act.직급.values}, index=ids)
        dmed = ot_p.groupby(d.부서).transform('median')
        d['ot_ratio'] = (ot_r / ot_p.where(ot_p > 1, dmed)).fillna(1.0)
        d['ot_level'] = ot_r
        d['late_pct'] = late.groupby(d.부서).rank(pct=True).fillna(.5) * 100
        d['leave_spike'] = (lv_r - lv_p).fillna(0)
        v = self.V[self.V.확정일 <= cut.to_timestamp(how='end')] if cfg['leak_check'] else self.V
        v = v.sort_values('평가연도')
        gb = v.groupby('사번')
        last_raw = gb.등급.last().reindex(ids)           # 최신 평가행의 등급 (빈칸 가능)
        has_row = pd.Series(ids, index=ids).isin(v.사번)
        lastg = gb.g.agg(lambda x: x.iloc[-1]).reindex(ids)
        prevg = gb.g.agg(lambda x: x.iloc[-2] if len(x) > 1 else np.nan).reindex(ids)
        d['grade_blank'] = (has_row & lastg.isna()).astype(int).values
        d['grade'] = lastg
        d['eval_drop'] = (prevg - lastg).fillna(0)
        R = self.R
        r = R[R.연도.lt(T.year) | (R.연도.eq(T.year) & (T.month > 4))].sort_values('연도').groupby('사번').인상률.last().reindex(ids)
        d['raise'] = r.fillna(r.median())
        d['raise_gap'] = d.groupby('부서')['raise'].transform('mean') - d['raise']
        ten = (T.to_timestamp() - act.set_index('사번').입사일.reindex(ids)).dt.days / 365
        d['tenure'] = ten.values
        d['t_1_3'] = ((ten >= 1) & (ten < 3)).astype(int).values
        d['t_gt8'] = (ten > 8).astype(int).values
        d['hi_low_pay'] = ((d.grade >= 4) & (d['raise'] < 2.0)).astype(int)
        d['data_short'] = ot_p.isna().astype(int).values
        if not cfg['leak_check']: d['future_gap'] = np.asarray(gone)
        ex = act.set_index('사번').reindex(ids)
        end = T.to_timestamp() + pd.Timedelta(days=90)
        d['y'] = ((ex.퇴사사유 == '자발') & (ex.퇴사일 < end)).astype(int).values
        num = [c for c in d.select_dtypes('number').columns if c not in ('grade',)]
        d[num] = d[num].fillna(d.groupby('부서')[num].transform('median')).fillna(0)
        d['T'] = str(T)
        return d

def flags(d):
    otp = d.groupby('부서').ot_level.rank(pct=True)
    f = pd.DataFrame({'t13': d.t_1_3, 't_gt8': d.t_gt8, 'drop': d.eval_drop >= 1, 'hlp': d.hi_low_pay,
                      'ot': (otp >= .8) & (d.ot_ratio > 1.0), 'late': d.late_pct >= 80,
                      'gap': d.raise_gap >= 2, 'leave': d.leave_spike >= 1}, index=d.index).astype(int)
    if 'future_gap' in d: f['future_gap'] = d.future_gap
    return f

def learn_points(D, cfg, T):
    from sklearn.linear_model import LogisticRegression
    Ts = pd.period_range(T - 32, T - 4, freq='M')
    hist = pd.concat([D.feats(t) for t in Ts if t > D.A.m.min() + 9]).reset_index(drop=True)
    n_leavers = int(D.E[(D.E.퇴사사유 == '자발') & (D.E.퇴사일 < (T - 1).to_timestamp(how='end'))].shape[0])
    if cfg['points'] != 'learned' or n_leavers < cfg['min_leavers'] or hist.y.sum() == 0:
        return pd.Series(DEFAULT_POINTS), hist, {'mode': 'default', 'n_leavers': n_leavers}
    F = flags(hist)
    m = LogisticRegression(max_iter=2000).fit(F, hist.y)
    c = pd.Series(m.coef_[0], index=F.columns)
    pts = (c / c.clip(lower=0).sum() * 100).round().astype(int)
    return pts, hist, {'mode': 'learned', 'n_leavers': n_leavers}

def backtest(D, hist, cfg, T):
    """시간순: 앞 구간에서 포인트 학습 → 뒤 구간 상위10% 적중률"""
    from sklearn.linear_model import LogisticRegression
    Ts = sorted(hist['T'].unique())
    if len(Ts) < 16 or hist.y.sum() < cfg['min_leavers']: return None
    tr = hist[hist['T'].isin(Ts[:len(Ts) - 12 - 3])]; te = hist[hist['T'].isin(Ts[-12:])]
    F = flags(tr); m = LogisticRegression(max_iter=2000).fit(F, tr.y)
    c = pd.Series(m.coef_[0], index=F.columns); p = c / c.clip(lower=0).sum() * 100
    s = flags(te) @ p; pr, rc = [], []
    for t, g in te.groupby('T'):
        k = int(round(len(g) * cfg['tiers'][0])); top = s.loc[g.index].sort_values(ascending=False).index[:k]
        pr.append(g.y.loc[top].mean()); rc.append(g.y.loc[top].sum() / max(1, g.y.sum()))
    return {'prec': float(np.mean(pr)), 'rec': float(np.mean(rc)), 'base': float(te.y.mean()), 'months': len(pr)}

def score(d, pts, cfg, seed=None):
    f = flags(d)
    pts = pts.reindex(f.columns).fillna(0)
    d = d.copy()
    d['score'] = (f @ pts).clip(0, 100).astype(int)
    d['n_reason'] = f.mul(pts > 0).sum(axis=1)
    if cfg['blank_grade'] == 'drop':          # 규칙 없음(A): 빈 등급 행이 사라짐
        d = d[d.grade_blank == 0]; f = f.loc[d.index]
    if cfg['tie_rule']:
        d = d.sort_values(['score', 'n_reason', 'ot_level', '사번'], ascending=[False, False, False, True])
    else:                                     # 규칙 없음(A): 동점은 입력 순서에 맡김
        d = d.sample(frac=1, random_state=seed).sort_values('score', ascending=False, kind='stable')
    n = len(d); a = int(round(n * cfg['tiers'][0])); b = int(round(n * (cfg['tiers'][0] + cfg['tiers'][1])))
    d['tier'] = ['상'] * a + ['중'] * (b - a) + ['하'] * (n - b)
    order = pts[pts > 0].sort_values(ascending=False).index
    d['reasons'] = [[LAB.get(c, c) for c in order if f.loc[i, c] == 1][:3] for i in d.index]
    return d

def dept_view(d, cfg):
    cnt = d.부서.value_counts()
    small = cnt[cnt < cfg['small_dept']].index
    return d.부서.where(~d.부서.isin(small), '기타(소규모 합산)')

def run(path, asof=None, cfg=None, out=None, seed=None, write=True):
    cfg = {**DEFAULT_CFG, **(cfg or {})}
    E, A, V, R, info = load(path)
    T = pd.Period(asof, freq='M') if asof else A.m.max() + 1
    D = Data(E, A, V, R, cfg)
    la, lv = D.leak_rows(T)
    info.update({'asof': str(T.to_timestamp().date()), 'cutoff': str((T - 1).to_timestamp(how='end').date()),
                 'excluded_future_attendance_rows': la, 'excluded_future_eval_rows': lv})
    pts, hist, pinfo = learn_points(D, cfg, T); info.update(pinfo)
    val = backtest(D, hist, cfg, T) if pinfo['mode'] == 'learned' else None
    d = score(D.feats(T), pts, cfg, seed)
    d['부서표시'] = dept_view(d, cfg)
    d['key'] = ['H-' + hashlib.sha256((cfg['salt'] + str(s)).encode()).hexdigest()[:6].upper() for s in d.사번]
    GR = {5: 'S', 4: 'A', 3: 'B', 2: 'C', 1: 'D'}
    d['등급표시'] = [('미분류' if b else GR.get(int(g), '-') if pd.notna(g) else '-') for g, b in zip(d.grade, d.grade_blank)]
    res = {'pts': pts, 'info': info, 'points': {LAB.get(k, k): int(v) for k, v in pts.items()}, 'val': val, 'd': d}
    if write:
        out = out or os.path.dirname(os.path.abspath(path))
        export(res, D, T, out, cfg)
    return res

def export(res, D, T, out, cfg):
    d, info = res['d'], res['info']
    ym = f'{T.year}{T.month:02d}'
    rows = pd.DataFrame({'익명키': d.key, '부서': d.부서표시, '직급': d.직급, '근속(년)': d.tenure.round(1),
                         '점수': d.score, '구간': d.tier, '근거': [', '.join(r) for r in d.reasons],
                         '최근3개월 초과근무(h)': d.ot_level.round(1), '평가': d.등급표시, '인상률(%)': d['raise'].round(1),
                         '신뢰도': np.where(d.data_short == 1, '낮음(근태 3개월 미만)', '보통')})
    org = rows.groupby('부서').agg(인원=('익명키', 'size'), 상=('구간', lambda s: (s == '상').sum()),
                                   평균점수=('점수', 'mean')).round(1).reset_index()
    hi = rows[rows.구간 == '상']
    top = pd.Series([r for x in d[d.tier == '상'].reasons for r in x]).value_counts()
    summ = [f"기준일 {info['cutoff']} (분석 월 {info['asof'][:7]}) 재직자 {len(rows)}명 중 '상' {len(hi)}명입니다.",
            f"'상'의 주요 근거는 {top.index[0]}({top.iloc[0]/len(hi):.0%}), {top.index[1]}({top.iloc[1]/len(hi):.0%})입니다." if len(top) > 1 else "",
            f"'상'이 가장 많은 부서는 {org.sort_values('상', ascending=False).iloc[0].부서}입니다. 점수는 면담 순서를 정하는 상대 점수이며 퇴사 확률이 아닙니다."]
    v = res['val']
    valrows = pd.DataFrame([{'항목': '포인트 방식', '값': '데이터로 산출' if info['mode'] == 'learned' else f"기본표(자발 퇴사 {info['n_leavers']}건 < {cfg['min_leavers']})"},
                            {'항목': '상위10% 적중률', '값': f"{v['prec']:.1%}" if v else '검증 불가'},
                            {'항목': '무작위 기준', '값': f"{v['base']:.1%}" if v else '-'},
                            {'항목': '제외한 기준일 이후 근태 행', '값': info['excluded_future_attendance_rows']},
                            {'항목': '제외한 기준일 이후 확정 평가 행', '값': info['excluded_future_eval_rows']},
                            {'항목': '평가 미분류 인원', '값': int(d.grade_blank.sum())}])
    os.makedirs(out, exist_ok=True)
    with pd.ExcelWriter(os.path.join(out, f'퇴직위험_결과_{ym}.xlsx')) as w:
        pd.DataFrame({'요약': [s for s in summ if s]}).to_excel(w, sheet_name='요약', index=False)
        rows.to_excel(w, sheet_name='직원별', index=False)
        org.to_excel(w, sheet_name='조직별', index=False)
        valrows.to_excel(w, sheet_name='검증', index=False)
        pd.DataFrame({'근거': list(res['points']), '포인트': list(res['points'].values())}).to_excel(w, sheet_name='점수표', index=False)
    pd.DataFrame({'익명키': d.key, '사번': d.사번}).to_csv(os.path.join(out, f'익명키_매핑_HR전용_{ym}.csv'), index=False, encoding='utf-8-sig')
    # 대시보드용 result.json
    dept_avg = d.groupby('부서표시')[['ot_level', 'raise']].mean()
    ms = [str(p) for p in pd.period_range(T - 12, T - 1, freq='M')]
    A = D.A[D.A.사번.isin(d.사번)]
    dep = d.set_index('사번').부서표시
    A = A.assign(dp=A.사번.map(dep))
    tr = A[A.연월.astype(str).isin(ms)].groupby(['dp', '연월']).초과근무시간.mean().round(1)
    trend = {k: [float(tr.get((k, m), np.nan)) for m in ms] for k in sorted(d.부서표시.unique())}
    thr = 40
    histn = []
    for t in pd.period_range(T - 11, T, freq='M'):
        if t == T: n = int((d.score >= thr).sum()); tot = len(d)
        else:
            dd = D.feats(t); fd = flags(dd); n = int(((fd @ res['pts'].reindex(fd.columns).fillna(0)).clip(0, 100) >= thr).sum()); tot = len(dd)
        histn.append({'m': str(t), 'n': n, 'tot': tot})
    emps = [dict(k=r.key, dp=r.부서표시, jg=r.직급, tn=round(float(r.tenure), 1), s=int(r.score), t=r.tier, rs=r.reasons,
                 ot=round(float(r.ot_level), 1), otd=round(float(dept_avg.loc[r.부서표시, 'ot_level']), 1),
                 gr=r.등급표시, dr=int(r.eval_drop), ra=round(float(r['raise']), 1),
                 rad=round(float(dept_avg.loc[r.부서표시, 'raise']), 1), low=int(r.data_short)) for _, r in d.iterrows()]
    out_json = {'asof': info['asof'], 'cutoff': info['cutoff'], 'points': res['points'],
                'val': v or {'prec': 0, 'rec': 0, 'base': 1, 'months': 0}, 'thr': thr, 'months': ms,
                'trend': trend, 'hist': histn, 'emps': emps, 'info': info}
    json.dump(out_json, open(os.path.join(out, 'result.json'), 'w', encoding='utf-8'), ensure_ascii=False, separators=(',', ':'))
    print('\n'.join(s for s in summ if s))
    print("저장:", os.path.join(out, f"퇴직위험_결과_{ym}.xlsx"), "/ result.json / 익명키 매핑 csv")

if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True); ap.add_argument('--asof'); ap.add_argument('--config'); ap.add_argument('--out')
    a = ap.parse_args()
    cfg = json.load(open(a.config, encoding='utf-8')) if a.config else {}
    try: run(a.input, a.asof, cfg, a.out)
    except StopError as e: print('중단:', e); sys.exit(2)
