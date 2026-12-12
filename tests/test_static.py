"""정적 검사: 파일만 읽어서 0.3.0 구성의 약속을 확인한다.

  S1 버전: plugin.json · marketplace.json 둘 다 0.3.0
  S2 에이전트 3개: name·description·tools 있음, name이 파일 이름과 같음
  S3 권한 분리: hr-reviewer 도구는 Read·Grep·Glob만, 아무 에이전트도 Write·Edit 없음
  S4 팀 규칙: 에이전트 3개 + 팀장 스킬의 규칙 블록이 TEAM_RULES.md 원본과 글자까지 같음
  S5 훅: hooks.json이 guard_share.py를 PreToolUse에 걸고, Bash·PowerShell·Write·Edit를 덮음. 모드는 환경변수로만
  S6 팀장 스킬: 다섯 결정·상태 전이(REVIEW→CHECK)·재시도 1회·fix_to 출처·비정상 정지가 적혀 있음
  S7 브리프 분리: 원본 엑셀 경로는 hr-analyst 브리프에만

사용: python tests/test_static.py
"""
import json, os, re, sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
rd = lambda *p: open(os.path.join(ROOT, *p), encoding='utf-8').read().replace('\r\n', '\n')
RULES = re.compile(r'<!-- TEAM_RULES:BEGIN -->(.*?)<!-- TEAM_RULES:END -->', re.S)
AGENTS = ['hr-analyst', 'dashboard-builder', 'hr-reviewer']


def front(text):
    m = re.match(r'---\n(.*?)\n---\n', text, re.S)
    return dict(re.findall(r'^(\w+):\s*(.*)$', m.group(1), re.M)) if m else {}


def main():
    f = []
    pj, mj = json.loads(rd('.claude-plugin', 'plugin.json')), json.loads(rd('.claude-plugin', 'marketplace.json'))
    if pj.get('version') != '0.3.0' or mj['plugins'][0].get('version') != '0.3.0':
        f.append(f"S1 버전 {pj.get('version')} / {mj['plugins'][0].get('version')}")

    canon = RULES.search(rd('TEAM_RULES.md')).group(1)
    for a in AGENTS:
        t = rd('agents', f'{a}.md')
        fm = front(t)
        if fm.get('name') != a or not fm.get('description') or not fm.get('tools'):
            f.append(f'S2 {a} 머리말 {fm}')
        tools = {x.strip() for x in fm.get('tools', '').split(',')}
        if a == 'hr-reviewer' and tools != {'Read', 'Grep', 'Glob'}:
            f.append(f'S3 hr-reviewer 도구 {sorted(tools)}')
        if tools & {'Write', 'Edit', 'MultiEdit', 'NotebookEdit'}:
            f.append(f'S3 {a}에 쓰기 도구 {sorted(tools)}')
        blocks = RULES.findall(t)
        if len(blocks) != 1 or blocks[0] != canon:
            f.append(f'S4 {a} 팀 규칙 블록이 원본과 다르거나 {len(blocks)}개')
    sk = rd('skills', 'monthly-report', 'SKILL.md')
    blocks = RULES.findall(sk)
    if len(blocks) != 1 or blocks[0] != canon:
        f.append(f'S4 monthly-report 팀 규칙 블록이 원본과 다르거나 {len(blocks)}개')

    hj = json.loads(rd('hooks', 'hooks.json'))
    pre = hj.get('hooks', {}).get('PreToolUse', [])
    mt = ' '.join(x.get('matcher', '') for x in pre)
    cmd = ' '.join(h.get('command', '') for x in pre for h in x.get('hooks', []))
    if 'guard_share.py' not in cmd or not all(k in mt for k in ['Bash', 'PowerShell', 'Write', 'Edit']):
        f.append(f'S5 훅 설정 matcher={mt} command={cmd}')
    g = rd('hooks', 'guard_share.py')
    if "os.environ.get('HR_SHARE_GUARD'" not in g or 'share_guard' in json.loads(rd('config.json')):
        f.append('S5 가드 모드는 사람이 정하는 환경변수로만 바뀌어야 함 (config에 두면 모델이 끌 수 있음)')

    for need in ['① 순서', '② 넘길 것', '③ 돌려받을 것', '④ 검토', '⑤ 멈춤', '재시도는 실행 전체에서 **1회**', 'check_run.py', 'HALT', '03_review.json',
                 'REVIEW ─json→ CHECK', 'check.json의 fix_to만', 'REVIEW invalid', 'CHECK err']:
        if need not in sk:
            f.append(f'S6 팀장 스킬에 "{need}" 없음')

    briefs = re.split(r'\*\*(hr-analyst|dashboard-builder|hr-reviewer)에게\*\*', sk)
    bmap = dict(zip(briefs[1::2], briefs[2::2]))
    if '엑셀:' not in bmap.get('hr-analyst', ''):
        f.append('S7 analyst 브리프에 엑셀 경로 없음')
    for a in ['dashboard-builder', 'hr-reviewer']:
        code = bmap.get(a, '').split('```')
        body = code[1] if len(code) > 1 else ''
        if not body or re.search(r'엑셀|\.xlsx|\.xls\b', body, re.I):
            f.append(f'S7 {a} 브리프가 없거나 엑셀 경로가 들어 있음')

    print('정적 검사 S1~S7:', '모두 통과' if not f else f'실패 {len(f)}건')
    for x in f:
        print(' -', x)
    sys.exit(1 if f else 0)


if __name__ == '__main__':
    main()
