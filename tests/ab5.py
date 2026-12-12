import sys; sys.path.insert(0, sys.argv[1])
import numpy as np, pandas as pd, hr_risk as H
from sklearn.linear_model import LogisticRegression
DATA=sys.argv[2]; T=pd.Period('2026-12',freq='M'); rows=[]
for sd in [7,11,23,42,99]:
    E,A,V,R,_=H.load(f'{DATA}/d{sd}.xlsx')
    for var,w in [('A_최근3개월(현행)',3),('B_최근6개월로_본다',6)]:
        cfg={**H.DEFAULT_CFG,'window':w}; D=H.Data(E,A,V,R,cfg); _,hist,_=H.learn_points(D,cfg,T)
        Ts=sorted(hist['T'].unique()); tr=hist[hist['T'].isin(Ts[:len(Ts)-15])]; te=hist[hist['T'].isin(Ts[-12:])]
        m=LogisticRegression(max_iter=2000).fit(H.flags(tr),tr.y); c=pd.Series(m.coef_[0],index=H.flags(tr).columns)
        s=H.flags(te)@(c/c.clip(lower=0).sum()*100)
        for t,g in te.groupby('T'):
            k=int(round(len(g)*.1)); top=s.loc[g.index].sort_values(ascending=False).index[:k]
            rows.append(dict(테스트='AB5_관측창',입력케이스=f'seed{sd}',반복=t,블라인드라벨='-',변형=var,지표='상위10% 적중률(월별)',값=round(float(g.y.loc[top].mean()),4),비고=''))
    print(sd,flush=True)
pd.DataFrame(rows).to_pickle('/home/user/sub/ab/out5.pkl')
