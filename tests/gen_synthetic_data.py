# 합성 HR 데이터 생성 (핸드북 스키마: 입사기록 / 월별근태 / 평가이력 / 보상)
import numpy as np, pandas as pd, sys
rng=np.random.default_rng(int(sys.argv[1]) if len(sys.argv)>1 else 7)
months=pd.period_range('2023-01','2026-11',freq='M')
depts={'영업':1.15,'개발':1.25,'생산':1.0,'인사':0.8,'재무':0.9,'마케팅':1.05,'CS':1.1,'구매':0.85}
emp=[];att=[];ev=[];rw=[]
nid=[0]
def hire(m,tenure_months=0):
    nid[0]+=1; d=rng.choice(list(depts))
    e=dict(사번=f'E{nid[0]:05d}',부서=d,직급=rng.choice(['사원','대리','과장','차장','부장'],p=[.4,.25,.2,.1,.05]),
           입사일=(m-tenure_months).to_timestamp()+pd.Timedelta(days=int(rng.integers(0,28))),
           성별=rng.choice(['M','F']),나이=int(rng.integers(24,58)),고용형태=rng.choice(['정규직','계약직'],p=[.88,.12]),
           퇴사일=pd.NaT,퇴사사유=None,
           _base_ot=rng.gamma(2,6),_perf=rng.normal(0,1),_hidden=rng.normal(0,1),_burn=0.0,_grade=None,_prev=None,_raise=None)
    emp.append(e); return e
for _ in range(1500): hire(months[0],int(rng.integers(1,180)))
grades=np.array([5,4,3,2,1]) # S A B C D
deptload={d:0.0 for d in depts}
for t,m in enumerate(months):
    for d in depts: deptload[d]=0.8*deptload[d]+rng.normal(0,2.5)
    active=[e for e in emp if pd.isna(e['퇴사일'])]
    if m.month==2:  # 전년도 평가 확정 (2월)
        for e in active:
            s=e['_perf']+rng.normal(0,.8)-0.4*e['_burn']
            g=int(np.clip(np.round(3+s),1,5)); e['_prev']=e['_grade']; e['_grade']=g
            ev.append(dict(사번=e['사번'],평가연도=m.year-1,등급='DCBAS'[g-1],확정일=m.to_timestamp()+pd.Timedelta(days=14)))
    if m.month==4:  # 인상 (4월)
        for e in active:
            g=e['_grade'] or 3
            r=max(0,rng.normal(2.0+0.9*(g-3),1.2) + (rng.normal(-1.2,.5) if rng.random()<.15 else 0))
            e['_raise']=r; rw.append(dict(사번=e['사번'],연도=m.year,인상률=round(r,2)))
    for e in active:
        # 번아웃 에피소드
        if rng.random()<0.025*depts[e['부서']]: e['_burn']=min(3,e['_burn']+rng.uniform(1,2))
        e['_burn']*=0.9
        ot=max(0,e['_base_ot']*depts[e['부서']]+deptload[e['부서']]+8*e['_burn']+rng.normal(0,4))
        late=int(np.clip(rng.poisson(ot/6),0,22)); lv=rng.poisson(0.8+0.7*e['_burn']+0.5*max(e['_hidden'],0))
        att.append(dict(사번=e['사번'],연월=str(m),초과근무시간=round(ot,1),야근일수=late,휴가일수=int(lv)))
        e['_last_ot']=e.get('_ot3',[])
        e['_ot3']=(e.get('_ot3',[])+[ot])[-3:]
        e['_ot9']=(e.get('_ot9',[])+[ot])[-9:]
    # 퇴사 결정 (실제 원인: 번아웃, 평가하락, 고성과자 저보상, 근속 1~3년, 숨은 요인=외부 오퍼)
    for e in active:
        ten=(m.to_timestamp()-e['입사일']).days/365
        drop=(e['_prev']-e['_grade']) if e['_prev'] and e['_grade'] else 0
        g=e['_grade'] or 3; r=e['_raise'] if e['_raise'] is not None else 2.0
        logit=(-5.6+0.75*e['_burn']+0.45*max(drop,0)+0.35*e['_hidden']
               +(0.9 if 1<=ten<3 else 0.3 if ten<1 else -0.4 if ten>8 else 0)
               +(1.1 if (g>=4 and r<2.0) else 0)   # 상호작용: 고성과자 저보상
               +0.15*max(0,2.5-r))
        if rng.random()<1/(1+np.exp(-logit)):
            e['퇴사일']=m.to_timestamp()+pd.Timedelta(days=int(rng.integers(0,28))); e['퇴사사유']='자발'
        elif e['고용형태']=='계약직' and rng.random()<0.02:
            e['퇴사일']=m.to_timestamp()+pd.Timedelta(days=27); e['퇴사사유']='계약만료'
        elif e['나이']+ten>=60 and rng.random()<0.05:
            e['퇴사일']=m.to_timestamp()+pd.Timedelta(days=27); e['퇴사사유']='정년'
        elif rng.random()<0.0008:
            e['퇴사일']=m.to_timestamp()+pd.Timedelta(days=15); e['퇴사사유']='권고사직'
    # 충원
    for _ in range(int(rng.poisson(max(0,1500-len([e for e in emp if pd.isna(e['퇴사일'])]))*0.6))): hire(m)
cols=['사번','부서','직급','입사일','퇴사일','퇴사사유','고용형태','성별','나이']
E=pd.DataFrame(emp)[cols]
out=sys.argv[2] if len(sys.argv)>2 else '/tmp/sim/HR_합성데이터.xlsx'
with pd.ExcelWriter(out) as w:
    E.to_excel(w,sheet_name='입사기록',index=False); pd.DataFrame(att).to_excel(w,sheet_name='월별근태',index=False)
    pd.DataFrame(ev).to_excel(w,sheet_name='평가이력',index=False); pd.DataFrame(rw).to_excel(w,sheet_name='보상',index=False)
print(len(E), (E.퇴사사유=='자발').sum(), E.퇴사사유.value_counts().to_dict(), len(att))
