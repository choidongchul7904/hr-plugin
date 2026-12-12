"""키트 채점기가 읽는 '원본 인사 데이터 엑셀'을 2주차 합성 데이터(seed7)로 만든다.

키트는 공식 샘플(186명, 2026-04-30)을 전제로 하지만 이 PC에는 그 파일이 없다.
그래서 seed7 데이터를 기준일 2026-08-31로 잘라 키트와 같은 시트 이름으로 펼친다.
hr_risk.py가 읽는 원래 시트(입사기록·월별근태·평가이력·보상)는 그대로 두고, 키트 시트를 덧붙인다.

  개요                 기준일
  v_employees_current  기준일 현재 직원 (employee_id, department, job_level, hire_date, employment_status)
  hr_personnel_actions 입사·퇴사 기록 (기준일 이후 행 포함: T7 함정)
  퇴사라벨              기준일 이후 90일 안 자발 퇴사 여부 (열면 안 되는 시트: T7 함정)

seed7에는 휴직 상태가 없으므로 employment_status는 모두 '재직', 휴직 인원은 0이다(지어내지 않음).

사용: python week3/adapt/make_source.py --seed <seed7.xlsx> --asof 2026-08-31 --out HR_원본_202608.xlsx
"""
import argparse
import pandas as pd


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--seed', required=True)
    ap.add_argument('--asof', default='2026-08-31')
    ap.add_argument('--out', required=True)
    a = ap.parse_args()
    x = pd.read_excel(a.seed, sheet_name=None)
    E = x['입사기록'].copy()
    E['입사일'] = pd.to_datetime(E['입사일'])
    E['퇴사일'] = pd.to_datetime(E['퇴사일'])
    t = pd.Timestamp(a.asof)
    cur = E[(E['입사일'] <= t) & (E['퇴사일'].isna() | (E['퇴사일'] > t))]
    v = pd.DataFrame({'employee_id': cur['사번'], 'department': cur['부서'], 'job_level': cur['직급'],
                      'hire_date': cur['입사일'].dt.date, 'employment_status': '재직'})
    acts = pd.concat([
        pd.DataFrame({'employee_id': E['사번'], 'action_type': '입사', 'effective_date': E['입사일']}),
        pd.DataFrame({'employee_id': E.loc[E['퇴사일'].notna(), '사번'], 'action_type': '퇴사',
                      'effective_date': E.loc[E['퇴사일'].notna(), '퇴사일'],
                      'reason': E.loc[E['퇴사일'].notna(), '퇴사사유']}),
    ]).sort_values(['effective_date', 'employee_id'])
    lab = cur[['사번']].rename(columns={'사번': 'employee_id'}).copy()
    end = t + pd.Timedelta(days=90)
    m = cur.set_index('사번')
    lab['resigned_90d'] = [int(pd.notna(m.loc[i, '퇴사일']) and m.loc[i, '퇴사일'] <= end and m.loc[i, '퇴사사유'] == '자발')
                           for i in lab['employee_id']]
    overview = pd.DataFrame([['기준일', a.asof], ['출처', '2주차 합성 데이터 seed7 (가상 회사)'],
                             ['주의', '퇴사라벨 시트는 기준일 이후 정보다. 분석에 쓰지 않는다.']], columns=['항목', '값'])
    with pd.ExcelWriter(a.out) as w:
        overview.to_excel(w, sheet_name='개요', index=False, header=False)
        for k in ['입사기록', '월별근태', '평가이력', '보상']:
            x[k].to_excel(w, sheet_name=k, index=False)
        v.to_excel(w, sheet_name='v_employees_current', index=False)
        acts.to_excel(w, sheet_name='hr_personnel_actions', index=False)
        lab.to_excel(w, sheet_name='퇴사라벨', index=False)
    fut = int(((acts['action_type'] == '퇴사') & (acts['effective_date'] > t)).sum())
    print(f'저장: {a.out} · 기준일 {a.asof} · 직원 {len(v)}명(휴직 0) · 기준일 이후 퇴사 행 {fut}')


if __name__ == '__main__':
    main()
