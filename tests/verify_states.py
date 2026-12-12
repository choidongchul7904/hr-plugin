"""팀장 상태 전이(skills/monthly-report/SKILL.md 3절) 전수 검증.

명세 (불변식)
  I1 종료: 모든 실행은 REPORT 또는 HALT로 끝난다.
  I2 보고 조건: REPORT는 마지막 시도의 기계 검사와 검토가 둘 다 PASS일 때만.
  I3 재시도 한도: 재시도는 실행 전체에서 1회 이하.
  I4 최신 화면: CHECK·REVIEW 시점의 화면(BUILD)은 마지막 ANALYZE 이후에 만들어졌다.
  I5 오류 정지: ANALYZE·BUILD가 err면 그 뒤 단계로 가지 않고 HALT.
  I6 불일치 정지: 기계 검사와 검토 판정이 다르면 HALT (사람 판단).
  I7 독립 검토: 검토(REVIEW)는 같은 시도의 기계 검사(CHECK)보다 먼저 한다(검토자가 check.json을 볼 수 없음).
  I8 비정상 정지: 검토 응답이 형식에 안 맞거나(invalid) 기계 검사가 오류(err)면 HALT.
  I9 재시도 대상: 재시도 담당은 기계 검사의 fix_to만 따른다.

단계: 읽기(앞 단계 결과) → 판단(DECIDE) → 쓰기(다음 상태).
각 단계의 결과(ok/err, PASS/FAIL+fix_to, invalid)를 상태 기계의 갈래를 따라 깊이 우선으로 모두 펼친다.
한 실행의 단계 수는 최대 8(시도 2회 × 4단계)로 12 이하이므로 표본이 아니라 전수 검사다.

사용: python tests/verify_states.py          (v1 검증)
      python tests/verify_states.py --naive  (기획안 초안의 RETRY(fix_to)→REVIEW 전이: 위반 표 출력)
"""
import sys

ANALYZE, BUILD, CHECK, REVIEW = 'ANALYZE', 'BUILD', 'CHECK', 'REVIEW'
OUT = {ANALYZE: ['ok', 'err'], BUILD: ['ok', 'err'],
       CHECK: [('PASS', None), ('FAIL', 'analyst'), ('FAIL', 'builder'), ('FAIL', None), 'err'],
       REVIEW: [('PASS', None), ('FAIL', 'analyst'), ('FAIL', 'builder'), 'invalid']}
ORDER_V1 = {ANALYZE: BUILD, BUILD: REVIEW, REVIEW: CHECK}   # SKILL.md 3절


def step_v1(state, ctx, outcome):
    """SKILL.md 3절 그대로: ANALYZE → BUILD → REVIEW → CHECK → DECIDE. 반환: 다음 상태."""
    if state in (ANALYZE, BUILD):
        return ORDER_V1[state] if outcome == 'ok' else 'HALT'
    if state == REVIEW:
        if outcome == 'invalid':
            return 'HALT'
        ctx['review'] = outcome
        return CHECK
    if state == CHECK:
        if outcome == 'err':
            return 'HALT'
        ctx['check'] = outcome
        cv, fix = outcome
        rv = ctx['review'][0]
        if cv == 'PASS' and rv == 'PASS':
            return 'REPORT'
        if cv != rv:
            return 'HALT'
        if ctx['retries'] >= 1 or fix is None:
            return 'HALT'
        ctx['retries'] += 1
        ctx['retry_to'] = fix
        return ANALYZE if fix == 'analyst' else BUILD


def step_naive(state, ctx, outcome):
    """기획안 초안: ANALYZE → BUILD → CHECK → REVIEW, FAIL → RETRY(검토자 fix_to, 1회) → 바로 REVIEW.
    불일치 규칙·오류 정지 없음, 검토 판정만 본다."""
    if state == ANALYZE:
        return BUILD if outcome == 'ok' else 'HALT'
    if state == BUILD:
        return CHECK if outcome == 'ok' else 'HALT'
    if state == CHECK:
        ctx['check'] = outcome if outcome != 'err' else ('FAIL', None)
        return REVIEW
    if state == REVIEW:
        rv, fix = outcome if outcome != 'invalid' else ('PASS', None)  # 형식이 깨진 응답을 통과로 읽어 버림
        ctx['review'] = outcome
        if rv == 'PASS':
            return 'REPORT'
        if ctx['retries'] >= 1:
            return 'HALT'
        ctx['retries'] += 1
        ctx['rerun'] = fix or 'builder'
        ctx['retry_to'] = ctx['rerun']
        return 'RERUN'


def verdict(o):
    return o[0] if isinstance(o, tuple) else o


def enumerate_all(step, limit=20):
    """상태 기계를 깊이 우선으로 따라가며 모든 결과 조합을 끝까지 펼친다(전수)."""
    paths = []

    def dfs(state, ctx, trace):
        if state in ('REPORT', 'HALT') or len(trace) >= limit:
            paths.append((state, trace))
            return
        stage = state
        if state == 'RERUN':
            stage = ANALYZE if ctx['rerun'] == 'analyst' else BUILD
        for o in OUT[stage]:
            c = {k: v for k, v in ctx.items()}
            if state == 'RERUN':
                c.pop('rerun')
                nxt = 'HALT' if o == 'err' else REVIEW
            else:
                nxt = step(state, c, o)
            dfs(nxt, c, trace + [(stage, o, c.get('retry_to') if nxt in (ANALYZE, BUILD, 'RERUN') and state in (CHECK, REVIEW) else None)])

    dfs(ANALYZE, {'retries': 0}, [])
    return [(end, tr, check_invariants(end, tr)) for end, tr in paths]


def check_invariants(end, tr):
    v = []
    if end not in ('REPORT', 'HALT'):
        v.append('I1 종료하지 않음')
    last_a = last_b = last_r = -1
    retries = 0
    pending = {}   # 이번 시도의 판정 {REVIEW: 값, CHECK: 값}
    for i, (st, o, retry_to) in enumerate(tr):
        is_last = i == len(tr) - 1
        if st == ANALYZE:
            last_a = i
        if st == BUILD:
            last_b = i
        if st in (CHECK, REVIEW) and last_b < last_a:
            v.append('I4 낡은 화면을 검사·검토')
        if o in ('err', 'invalid') and not is_last:
            v.append('I5·I8 오류·형식 오류 뒤 진행')
        if st == REVIEW:
            last_r = i
            pending[REVIEW] = o
        if st == CHECK:
            if last_r < last_b:
                v.append('I7 검토보다 기계 검사가 먼저(검토자가 결과를 볼 수 있음)')
            pending[CHECK] = o
        if REVIEW in pending and CHECK in pending:
            rv, cv = verdict(pending[REVIEW]), verdict(pending[CHECK])
            if rv in ('PASS', 'FAIL') and cv in ('PASS', 'FAIL') and rv != cv and not is_last:
                v.append('I6 판정 불일치인데 진행')
            if retry_to is not None:
                retries += 1
                if not isinstance(pending[CHECK], tuple) or retry_to != pending[CHECK][1]:
                    v.append('I9 기계 검사 fix_to가 아닌 담당에게 재시도')
                nxt = tr[i + 1][0] if not is_last else None
                if nxt != (ANALYZE if retry_to == 'analyst' else BUILD):
                    v.append('I9 재시도 시작 단계가 fix_to와 다름')
            if retry_to is not None or is_last:
                pending = {}
        elif retry_to is not None:  # 한쪽 판정만 보고 재시도
            retries += 1
            v.append('I9 기계 검사 없이 재시도')
            pending = {}
    if retries > 1:
        v.append('I3 재시도 2회 이상')
    if end == 'REPORT':
        rs = [o for st, o, _ in tr if st == REVIEW]
        cs = [o for st, o, _ in tr if st == CHECK]
        fresh_c = any(st == CHECK and k > last_b for k, (st, _, _) in enumerate(tr))
        fresh_r = any(st == REVIEW and k > last_b for k, (st, _, _) in enumerate(tr))
        if not (rs and cs and verdict(rs[-1]) == 'PASS' and verdict(cs[-1]) == 'PASS' and fresh_c and fresh_r):
            v.append('I2 최신 기계 검사·검토가 둘 다 PASS가 아닌데 보고')
    return sorted(set(v))


def main():
    naive = '--naive' in sys.argv
    res = enumerate_all(step_naive if naive else step_v1)
    bad = [r for r in res if r[2]]
    ends = {s: sum(r[0] == s for r in res) for s in ('REPORT', 'HALT')}
    print(f"{'초안(naive)' if naive else 'v1'}: 실행 순서 {len(res)}개 전수 · REPORT {ends['REPORT']} · HALT {ends['HALT']} · 위반 {len(bad)}")
    if bad:
        print('| # | 실행 순서 | 끝 | 위반 |\n|---|---|---|---|')
        for i, (s, t, v) in enumerate(bad[:12], 1):
            seq = ' → '.join(f'{a}:{o if not isinstance(o, tuple) else o[0] + ("/" + o[1] if o[1] else "")}' for a, o, _ in t)
            print(f'| {i} | {seq} | {s} | {", ".join(v)} |')
        if len(bad) > 12:
            print(f'... 외 {len(bad) - 12}개')
    sys.exit(1 if bad and not naive else 0)


if __name__ == '__main__':
    main()
