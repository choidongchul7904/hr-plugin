"""원본 인사 데이터 엑셀의 기준값(기준일·직원 수·휴직 수·기준일 이후 퇴사 행 수)을 읽는다. 파일은 고치지 않는다.

팀장이 시작할 때 한 번 실행해 검토자 브리프와 기계 검사(check_run.py --source)에 쓴다.
'퇴사라벨' 시트는 열지 않는다(T7).

사용: python source_facts.py --input HR_원본_202608.xlsx
출력: as_of=YYYY-MM-DD total=N on_leave=N future_resign_rows=N
"""
import argparse, datetime, json, sys


def facts(path):
    from openpyxl import load_workbook
    wb = load_workbook(path, read_only=True, data_only=True)
    need = {'개요', 'v_employees_current'}
    if not need <= set(wb.sheetnames):
        raise SystemExit(f'중단: 필요한 시트가 없습니다: {sorted(need - set(wb.sheetnames))}')
    as_of = None
    for r in wb['개요'].iter_rows(values_only=True):
        if r and r[0] == '기준일':
            as_of = str(r[1])[:10]
    rows = list(wb['v_employees_current'].iter_rows(values_only=True))
    h, body = list(rows[0]), [r for r in rows[1:] if r and r[0] is not None]
    st = h.index('employment_status') if 'employment_status' in h else None
    on_leave = sum(1 for r in body if st is not None and r[st] == '휴직')
    fut = 0
    if 'hr_personnel_actions' in wb.sheetnames and as_of:
        pr = list(wb['hr_personnel_actions'].iter_rows(values_only=True))
        ph = list(pr[0]); t, d = ph.index('action_type'), ph.index('effective_date')
        lim = datetime.datetime.strptime(as_of, '%Y-%m-%d')
        fut = sum(1 for r in pr[1:] if r[t] == '퇴사' and r[d] and r[d] > lim)
    ids = [str(r[h.index('employee_id')]) for r in body]
    return {'as_of': as_of, 'total': len(body), 'on_leave': on_leave, 'future_resign_rows': fut, 'ids': ids}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--input', required=True)
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    f = facts(a.input)
    if a.json:
        print(json.dumps({k: v for k, v in f.items() if k != 'ids'}, ensure_ascii=False))
    else:
        print(f"as_of={f['as_of']} total={f['total']} on_leave={f['on_leave']} future_resign_rows={f['future_resign_rows']}")


if __name__ == '__main__':
    main()
