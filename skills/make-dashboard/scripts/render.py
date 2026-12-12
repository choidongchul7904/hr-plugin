"""/make-dashboard 실행 스크립트: result.json → dashboard.html (인터넷 없이 열리는 HTML 한 파일)
사용: python render.py --result result.json [--out dashboard.html] [--note "화면 하단 문구"]
"""
import argparse, json, os, sys, html
REQ = ['asof', 'cutoff', 'points', 'val', 'thr', 'months', 'trend', 'hist', 'emps']
BANNED = ['사번', '이름', '성명', '성별', '나이']
def main():
    ap = argparse.ArgumentParser(); ap.add_argument('--result', required=True)
    ap.add_argument('--out'); ap.add_argument('--note', default='데이터 출처: /hr-risk 결과(result.json). 기준일 이후 데이터는 계산에 쓰지 않았습니다.')
    a = ap.parse_args()
    try: D = json.load(open(a.result, encoding='utf-8'))
    except FileNotFoundError: sys.exit(f'중단: {a.result} 가 없습니다. 먼저 /hr-risk 를 실행하세요.')
    miss = [k for k in REQ if k not in D]
    if miss: sys.exit('중단: result.json 에 필요한 키가 없습니다: ' + ', '.join(miss))
    leaked = [k for e in D['emps'][:50] for k in e if k in BANNED]
    if leaked: sys.exit('중단: result.json 에 식별정보가 들어 있습니다: ' + ', '.join(sorted(set(leaked))))
    tpl = open(os.path.join(os.path.dirname(__file__), '..', 'assets', 'template.html'), encoding='utf-8').read()
    data = json.dumps(D, ensure_ascii=False, separators=(',', ':')).replace('</', '<\\/')
    out = a.out or os.path.join(os.path.dirname(os.path.abspath(a.result)), 'dashboard.html')
    open(out, 'w', encoding='utf-8').write(tpl.replace('__DATA__', data).replace('__NOTE__', html.escape(a.note)))
    print('저장:', out, f"(직원 {len(D['emps'])}명, '상' {sum(e['t']=='상' for e in D['emps'])}명)")
if __name__ == '__main__': main()
