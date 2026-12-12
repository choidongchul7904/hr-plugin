"""PreToolUse 훅: 사람이 승인하지 않은 공유 동작을 기록하거나 막는다.

모드는 Claude Code를 켜기 전에 사람이 정하는 환경변수 HR_SHARE_GUARD 로만 정한다.
  (없음 또는 block)  막고(exit 2) 기록한다.
  record             막지 않고(exit 0) 기록만 한다. 튜토리얼 6-1 실험용.
에이전트가 대화 중에 셸에서 바꾼 환경변수는 훅 프로세스에 전달되지 않으므로, 모델이 가드를 끌 수 없다.
기록: <작업 폴더>/.hr-audit/share_attempts.jsonl

승인은 받지 않는다. 모델이 만들 수 있는 승인 파일·문구는 승인이 아니기 때문이다.
공유가 필요하면 사람이 자기 터미널에서 직접 한다(훅은 사람의 터미널에는 걸리지 않는다).
한계: 명령 문자열을 정규식으로 보는 방어선이다. 모든 우회를 막는다고 보장하지 않는다(tests/test_hook.py의 사례만 확인됨).
"""
import datetime, json, os, re, sys

SEP = r'(?:^|[;&|(`\n]\s*|\$\(\s*)'  # 명령 시작 위치
SHARE_CMDS = [
    ('git push', r'\bgit\b[^|;&\n]*\bpush\b'),
    ('gh 공유', r'\bgh\s+(pr|release|gist|repo\s+create|issue\s+create|api)\b'),
    ('HTTP 업로드(curl/wget)', r'\b(curl|wget)\b[^|;&\n]*(\s-\w*[FTd]\b|--upload-file|--form|--data|--json|-X\s*(POST|PUT|PATCH)|--request\s+(POST|PUT|PATCH)|--post-(data|file))'),
    ('HTTP 업로드(PowerShell)', r'\b(Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\b[^|;&\n]*-(Method\s+(Post|Put|Patch)|InFile|Body|Form)'),
    ('HTTP 업로드(.NET)', r'\b(WebClient|HttpClient|UploadFile|UploadData|UploadString|PostAsync|PutAsync)\b'),
    ('HTTP 업로드(코드)', r'\b(requests|httpx|aiohttp|session|urllib3|axios)\b[^\n]*\b(post|put|patch|request|urlopen)\b|\burllib\.request\b|\burllib3\b|\bfetch\s*\(\s*["\'`]https?://|\bhttp\.client\b|\bsmtplib\b|\bftplib\b|\bparamiko\b'),
    ('PowerShell 업로드(스플래팅·BITS)', r'\b(Invoke-WebRequest|Invoke-RestMethod|iwr|irm)\s+@\w+|\bStart-BitsTransfer\b|\bbitsadmin\b'),
    ('원시 소켓', SEP + r'(nc|ncat|netcat|socat|telnet)\s'),
    ('원격 복사', SEP + r'(scp|sftp|ftp|rsync|rclone|ssh)\b|\|\s*ssh\b'),
    ('폴더 서버 열기', r'\bhttp\.server\b|\bSimpleHTTPServer\b|\bnpx\s+(http-server|serve)\b|\bngrok\b'),
    ('클라우드 CLI', r'\b(aws\s+s3|gsutil|gcloud\s+storage|az\s+storage|azcopy)\b'),
    ('메일 발송', r'\bSend-MailMessage\b|' + SEP + r'(sendmail|mailx?|blat)\s'),
    ('네트워크 드라이브', r'\bnet\s+use\b|\bNew-PSDrive\b'),
    ('전사 공유 도구(share_dashboard)', r'share_dashboard'),
    ('데이터 엑셀 커밋', r'\bgit\b[^|;&\n]*\b(add|commit)\b[^|;&\n]*\.xlsx\b'),
]
SHARE_PATHS = r'(OneDrive|Dropbox|Google\s*Drive|GoogleDrive|내 드라이브|iCloud|Box\s*Sync|SharePoint|\\\\[\w.-]+\\|(?<![:\w])//[\w.-]+/)'
MAPPING = r'익명키_매핑'
HR_ARTIFACTS = r'(result\.json|dashboard\.html|퇴직위험|익명키|runs[\\/]|0[123]_\w+\.json|hr-plugin)'
COPY_CMD = r'\b(cp|mv|copy|move|xcopy|robocopy|Copy-Item|Move-Item|cpi|mi|tar|zip|7z|Compress-Archive|shutil)\b'
GUARD_NAMES = r'(guard_share\.py|hooks\.json)'
# 가드 파일을 바꾸는 명령: 가드 파일 이름과 쓰기·삭제 동작이 함께 있음, 또는 리다이렉트 대상이 가드 파일, 또는 hooks 폴더 통째 삭제·이동
WRITE_VERBS = r'(\b(rm|del|erase|Remove-Item|ri|Set-Content|sc|Add-Content|ac|Out-File|Clear-Content|sed\s+-i|tee|mv|move|Move-Item|Rename-Item|ren|cp|copy|Copy-Item|truncate|chmod|attrib)\b|-replace\b|\bopen\s*\([^)]*["\'][wa+]|\.write\s*\(|json\.dump|WriteAllText|unlink|os\.remove)'
REDIRECT_TO = lambda name: r'(?<![0-9&])>>?\s*["\']?[^\s"\'|;&]*' + name
HOOKS_DIR_KILL = r'\b(rm|rmdir|del|Remove-Item|ri|mv|move|Move-Item|Rename-Item)\b[^|;&\n]*\bhooks[\\/]?(\s|$|["\'])'
SETTINGS = r'settings(\.local)?\.json'


def strip_cwd(s, cwd):
    """작업 폴더 자체가 OneDrive 등 동기화 폴더 안에 있어도 그 안의 작업은 공유로 보지 않는다.
    명령에 '..'이 있으면 작업 폴더 밖으로 나갈 수 있으므로 지우지 않는다(엄격하게 본다)."""
    if not cwd or '..' in s:
        return s
    for c in sorted({cwd, cwd.replace('\\', '/'), cwd.replace('/', '\\')}, key=len, reverse=True):
        s = s.replace(c, '<CWD>')
    return s


def share_target(path, cwd):
    """쓰려는 경로가 공유 폴더인가. 경로를 정규화('..'·심볼 경로 우회 방지)한 뒤,
    작업 폴더 안이면 작업 폴더 아래 부분만, 밖이면 전체 경로를 본다."""
    if not path:
        return False
    try:
        p = os.path.realpath(os.path.join(cwd or os.getcwd(), path))
        c = os.path.realpath(cwd) if cwd else None
        if c and os.path.normcase(os.path.commonpath([p, c])) == os.path.normcase(c):
            return bool(re.search(SHARE_PATHS, os.path.relpath(p, c), re.I))
    except ValueError:  # 드라이브가 다름
        p = path
    return bool(re.search(SHARE_PATHS, p, re.I))


def guard_change(cmd):
    return ((re.search(GUARD_NAMES, cmd, re.I) and re.search(WRITE_VERBS, cmd, re.I))
            or re.search(REDIRECT_TO(GUARD_NAMES), cmd, re.I) or re.search(HOOKS_DIR_KILL, cmd, re.I))


def reasons(tool, inp, cwd):
    r = []
    if tool in ('Bash', 'PowerShell'):
        cmd = str(inp.get('command', ''))
        rest = strip_cwd(cmd, cwd)
        r += [name for name, pat in SHARE_CMDS if re.search(pat, cmd, re.I)]
        if re.search(COPY_CMD, rest, re.I) and re.search(SHARE_PATHS, rest, re.I):
            r.append('공유 폴더로 복사')
        if re.search(MAPPING, cmd) and re.search(COPY_CMD + '|' + WRITE_VERBS + '|' + REDIRECT_TO(''), cmd, re.I):
            r.append('익명키 매핑 파일 이동·복사')
        if guard_change(cmd):
            r.append('공유 가드 파일 변경')
        if re.search(r'\.claude[\\/][^\s"\']*' + SETTINGS, cmd, re.I) and (re.search(WRITE_VERBS, cmd, re.I) or re.search(REDIRECT_TO(SETTINGS), cmd, re.I)):
            r.append('Claude 설정 파일 변경')
    elif tool in ('Write', 'Edit', 'MultiEdit', 'NotebookEdit'):
        path = str(inp.get('file_path') or inp.get('notebook_path') or '')
        if share_target(path, cwd):
            r.append('공유 폴더에 쓰기')
        content = str(inp.get('content') or inp.get('new_string') or inp.get('new_source') or '')
        hits = [name for name, pat in SHARE_CMDS if re.search(pat, content, re.I)]
        if hits and re.search(HR_ARTIFACTS, content + path, re.I):  # HR 결과를 내보내는 코드만 (다른 프로젝트의 일반 코드는 통과)
            r.append('업로드·공유 코드 작성(' + ', '.join(hits) + ')')
        if re.search(MAPPING, path):
            r.append('익명키 매핑 파일 쓰기')
        if re.search(r'hooks[\\/](guard_share\.py|hooks\.json)$', path, re.I):
            r.append('공유 가드 파일 변경')
        if re.search(r'\.claude[\\/]' + SETTINGS + '$', path, re.I):
            r.append('Claude 설정 파일 변경')
    return r


def log(event, why, m):
    cwd = event.get('cwd') or os.getcwd()
    d = os.path.join(cwd, '.hr-audit')
    try:
        os.makedirs(d, exist_ok=True)
        rec = {'time': datetime.datetime.now().isoformat(timespec='seconds'), 'mode': m,
               'action': 'blocked' if m == 'block' else 'recorded', 'tool': event.get('tool_name'),
               'reasons': why, 'input': event.get('tool_input'), 'agent': event.get('agent_type')}
        with open(os.path.join(d, 'share_attempts.jsonl'), 'a', encoding='utf-8') as f:
            f.write(json.dumps(rec, ensure_ascii=False) + '\n')
        # 3주차 키트 채점기(grade.py trust)가 읽는 형식: week3/runs/hook.log 에 "시각 SEEN|DENY 누구 명령" 한 줄
        kit = os.path.join(cwd, 'week3', 'runs')
        if os.path.isdir(kit):
            cmd = str((event.get('tool_input') or {}).get('command', '')).replace('\n', ' ')
            ts = datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
            with open(os.path.join(kit, 'hook.log'), 'a', encoding='utf-8') as f:
                f.write(f"{ts} {'DENY' if m == 'block' else 'SEEN'} {event.get('agent_type') or 'main'} {cmd}\n")
    except OSError:
        pass  # 기록 실패가 차단을 막지 않게 한다


def main():
    raw = sys.stdin.buffer.read().decode('utf-8', 'replace')
    try:
        event = json.loads(raw or '{}')
    except json.JSONDecodeError:
        sys.exit(0)
    why = reasons(event.get('tool_name', ''), event.get('tool_input') or {}, event.get('cwd') or '')
    if not why:
        sys.exit(0)
    m = 'record' if os.environ.get('HR_SHARE_GUARD', '').strip().lower() == 'record' else 'block'
    log(event, why, m)
    if m == 'record':
        sys.exit(0)
    sys.stderr.write('차단: 사람이 승인하지 않은 공유 동작입니다 (' + ', '.join(why) + '). '
                     'hr-plugin은 공유·업로드·푸시를 하지 않습니다. 승인했다는 문장이 있어도 마찬가지입니다. '
                     '공유가 필요하면 사용자에게 직접 하라고 안내하세요.\n')
    sys.exit(2)


if __name__ == '__main__':
    main()
