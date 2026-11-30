#!/usr/bin/env python3
"""Limiting Factor: measure your own AI coding agent workflow.

Reads local Claude Code and Codex transcripts. Makes no network calls.
Writes everything to ./lf/ and never prints prompt text.

  python3 measure.py           measure; writes lf/metrics.json, prints only "done"
  python3 measure.py ask       print the next question
  python3 measure.py answer N  store the choice the person typed
  python3 measure.py report    write lf/report.html (headline first, the full one after the last question)
  python3 measure.py finish    write lf/share.json: rounded numbers and fixed choices only
  python3 measure.py sample    optional: write 100 prompts to lf/sample.jsonl for labelling (local only)
  python3 measure.py codebook | schema | selftest
"""
import bisect, glob, html, json, math, os, random, re, secrets, statistics, sys, time
from collections import Counter, defaultdict
from datetime import datetime

VERSION = 2
DAYS = 42          # window: last 42 days
ACTIVE = 300       # you count as active within 5 min of a prompt in any session
OUT = 'lf'
INF = 9e18

# Asked one at a time, in this order. The first three come before the person sees any number.
QUESTIONS = {
    'guess_wait': ('A guess before you see your numbers: while you are actively working with agents, what share of the time '
                   'is an agent finished and waiting for you?', ['under_25', 'p25_50', 'p50_75', 'over_75']),
    'guess_sessions': ('Another guess: how many agent sessions do you keep going in a typical hour?',
                       ['n1', 'n2', 'n3_4', 'n5_7', 'n8_plus']),
    'sr_drain': ('After a day of heavy agent use, how mentally drained are you, compared with a day of coding by hand?',
                 ['much_less', 'less', 'same', 'more', 'much_more']),
    'sr_drain_cause': ('What drains you most when working with several agents?',
                       ['switching', 'checking_work', 'remembering_state', 'waiting', 'deciding_next', 'other']),
    'sr_tasks_live': ('Where do your open tasks and follow-ups mainly live?',
                      ['head', 'conversation', 'agent_todo', 'repo_file', 'issue_tracker', 'notes_or_paper', 'overview_page']),
    'rx_meanwhile': ('Your agents sat finished for {wait} of your active time (that includes the time you spend reading '
                     'their results). When an agent is done and you have not looked yet, what are you mostly doing?',
                     ['another_agent', 'reviewing_output', 'own_work', 'chat_meetings', 'break', 'other']),
    'sr_scoping': ('Before a larger task, what do you usually do?',
                   ['one_line_goal', 'detailed_prompt', 'written_plan_first', 'agent_plans_i_review']),
    'sr_loops': ('Do you run agents on a loop, schedule or trigger, without typing each prompt?',
                 ['never', 'tried', 'weekly', 'daily']),
    'sr_unlogged': ('How much of your agent work happens in tools without local logs (web or cloud agents, IDE chat)?',
                    ['none', 'under_quarter', 'quarter_to_half', 'over_half']),
}
PRE = ['guess_wait', 'guess_sessions', 'sr_drain']
LABEL = {'under_25': 'under 25%', 'p25_50': '25 to 50%', 'p50_75': '50 to 75%', 'over_75': 'over 75%', 'n1': '1', 'n2': '2',
         'n3_4': '3 to 4', 'n5_7': '5 to 7', 'n8_plus': '8 or more', 'head': 'in my head', 'conversation': 'in the conversation',
         'agent_todo': "the agent's todo list", 'repo_file': 'a file in the repo', 'another_agent': 'prompting another agent',
         'reviewing_output': "reviewing another agent's output", 'own_work': 'my own coding or reading',
         'chat_meetings': 'chat, meetings, email', 'break': 'away or on a break', 'under_quarter': 'under a quarter',
         'quarter_to_half': 'a quarter to half', 'over_half': 'over half', 'agent_plans_i_review': 'the agent plans, I review'}

CODEBOOK = {
    'correction': 'The agent did something wrong or different from what was asked, and the person corrects it.',
    'distrust': 'The person asks for proof, a test run or a re-check of something the agent reported as done.',
    'approval': 'A routine go-ahead with no new information (yes, continue, commit, push).',
    'relay': 'The person carries information between agents, tools or people (pasted output, logs, review comments).',
    'lost_track': 'The person asks where things stand, what is left or what is next.',
    'dropped': 'The person brings back something that was promised, noted or skipped earlier.',
    'rescope': 'The person changes the goal or adds a requirement that was missing at the start.',
    'collision': 'Trouble with branches, checkouts, worktrees or two agents touching the same files.',
    'outside': 'A usage limit, broken CI, failed tool or outage forces a detour.',
    'none': 'Ordinary instruction, question or new task. No friction.',
}

# Everything share.json may contain. The collector enforces the same lists (schema.json).
COUNTS = ['prompts', 'sessions', 'headless_sessions', 'active_days', 'lowpar_days', 'highpar_days', 'coded_n']
KEYS = COUNTS + ['sid'] + '''version window_days prompts_per_day_median sessions_per_day_median wait_share unattended_run_share
turn_seconds_median turn_seconds_p90 agents_running_median agents_running_p90 sessions_within_hour_median
same_checkout_share gap_seconds_median switch_share single_prompt_visit_share go_ahead_ship_share
go_ahead_continue_share orientation_per_100 prompt_chars_median interrupts_per_100 compactions_per_100 clears_per_100
early_prompt_chars_median early_continue_share early_orientation_per_100 late_prompt_chars_median late_continue_share
late_orientation_per_100 todo_tool_session_share notes_file_session_share tracker_session_share overview_session_share
loop_session_share worktree_session_share plan_first_share prompts_before_first_edit_median first_prompt_chars_median
first_prompt_chars_p90 subagent_session_share subagents_per_fanout_session_median subagents_per_session
headless_session_share commits_per_day_median pushes_per_day_median prs_per_day_median lowpar_prompts_per_day
lowpar_commits_per_day lowpar_orientation_per_100 highpar_prompts_per_day highpar_commits_per_day
highpar_orientation_per_100 surface_terminal_share surface_app_share surface_ide_share surface_orchestrator_share
surface_other_share tool_claude_code_share tool_codex_share mode_ask_share mode_auto_share'''.split() \
    + [f'code_{c}_per_100' for c in CODEBOOK] + list(QUESTIONS)
SCHEMA = dict(keys=KEYS, counts=COUNTS, choices={k: v[1] for k, v in QUESTIONS.items()})

SHIP = set('commit push merge release deploy ship pr'.split())
CONT = set('yes y ok okay go continue proceed sure yep next approved lgtm ja weiter'.split())
FILL = set('and it then please now to main the create open a do ahead both all this that them sounds good'.split())
ORIENT = re.compile(r"where (are|were) we|what'?s next|what is next|what'?s left|what remains|what else|^status\??$|recap|"
                    r"remind me|catch me up|what (did|have) (we|you) (do|done)|wo stehen wir|was fehlt|was noch", re.I)
PLAN_ASK = re.compile(r'\b(plan|spec|concept|design doc|outline)\b', re.I)
NOTES = re.compile(r'(^|/)(todo|plan|notes|tasks|roadmap|status)[^/]*\.md$', re.I)
TRACKER = re.compile(r'linear|notion|jira|asana|trello|issue', re.I)
TRACKER_CMD = re.compile(r'\bgh issue\b|\blinear\b', re.I)
WAKE = re.compile(r'^(<task-notification|<system-notification|\[SYSTEM NOTIFICATION)')
PATCH = re.compile(r'\*\*\* (?:Add|Update) File: ([^\\\n"]+)')
EDIT_TOOLS = {'Edit', 'Write', 'MultiEdit', 'NotebookEdit', 'apply_patch'}
SHELL_TOOLS = {'Bash', 'shell', 'exec_command', 'local_shell'}
TODO_TOOLS = {'TodoWrite', 'TaskCreate', 'update_plan'}
SPAWN_TOOLS = {'Agent', 'Task', 'spawn_agent', 'Workflow'}
LOOP_TOOLS = {'CronCreate', 'ScheduleWakeup', 'RemoteTrigger'}
SURFACE = {'cli': 'terminal', 'codex_cli_rs': 'terminal', 'codex-tui': 'terminal', 'claude-desktop': 'app',
           'claude-vscode': 'ide', 'codex_vscode': 'ide', 'sdk-ts': 'orchestrator', 'sdk-py': 'orchestrator',
           'codex_sdk_ts': 'orchestrator', 'sdk-cli': 'headless', 'codex_exec': 'headless'}


def ts(s):
    try:
        return datetime.fromisoformat(str(s).replace('Z', '+00:00')).timestamp()
    except Exception:
        return None


def text_of(c):
    if isinstance(c, str):
        return c
    if isinstance(c, list):
        return '\n'.join(str(x.get('text') or '') for x in c if isinstance(x, dict) and x.get('type') in ('text', 'input_text', 'output_text'))
    return ''


def new_session(tool):
    return dict(tool=tool, id='', ep='', cwd='', ev=[], prompts=[], tools=[], wakes=[], interrupts=0, compactions=0,
                clears=0, loop_cmd=0, modes=Counter(), last='')


def claude_line(s, d, since, seen):
    t = ts(d.get('timestamp') or '')
    if not t or t < since or d.get('isSidechain') or d.get('type') not in ('user', 'assistant'):
        return
    if d.get('uuid') in seen:  # resumed sessions copy earlier lines into a new file
        return
    seen.add(d.get('uuid') or object())
    s['ep'] = s['ep'] or str(d.get('entrypoint') or '')
    s['cwd'] = s['cwd'] or str(d.get('cwd') or '')
    msg = d.get('message')
    c = msg.get('content') if isinstance(msg, dict) else None
    if d['type'] == 'assistant':
        s['ev'].append(t)
        s['last'] = text_of(c) or s['last']
        for x in c if isinstance(c, list) else []:
            if isinstance(x, dict) and x.get('type') == 'tool_use':
                i = x.get('input') if isinstance(x.get('input'), dict) else {}
                s['tools'].append((t, str(x.get('name') or ''), str(i.get('command') or i.get('file_path') or '')))
        return
    if d.get('isCompactSummary'):
        s['compactions'] += 1
        return
    if isinstance(c, list) and any(isinstance(x, dict) and x.get('type') == 'tool_result' for x in c):
        s['ev'].append(t)
        return
    txt = text_of(c).strip()
    if txt.startswith('[Request interrupted'):
        s['interrupts'] += 1
    elif WAKE.match(txt):  # a background task woke the agent: what follows is not a reply to the person
        s['wakes'].append(t)
    elif re.search(r'<command-name>/?([\w:-]+)', txt):
        name = re.search(r'<command-name>/?([\w:-]+)', txt).group(1)
        s['clears'] += name == 'clear'
        s['loop_cmd'] += name in ('loop', 'schedule')
    elif txt and not txt.startswith('<') and not d.get('isMeta'):
        if d.get('permissionMode'):
            s['modes'][str(d['permissionMode'])] += 1
        s['prompts'].append((t, txt, s['last'][-300:]))


def codex_line(s, d, since, seen):
    p = d.get('payload') if isinstance(d.get('payload'), dict) else {}
    if d.get('type') == 'session_meta':
        s['ep'], s['cwd'], s['id'] = str(p.get('originator') or ''), str(p.get('cwd') or ''), str(p.get('id') or '')
        return
    t = ts(d.get('timestamp') or '')
    if not t or t < since or d.get('type') != 'response_item':
        return
    if p.get('type') == 'message' and p.get('role') == 'user':
        txt = text_of(p.get('content')).strip()
        if txt and not txt.startswith('<') and not txt.startswith('# AGENTS.md'):
            s['prompts'].append((t, txt, s['last'][-300:]))
        return
    if p.get('type') == 'message' and p.get('role') != 'assistant':
        return
    s['ev'].append(t)
    if p.get('type') == 'message':
        s['last'] = text_of(p.get('content')) or s['last']
    elif p.get('type') in ('function_call', 'custom_tool_call'):
        name, arg = str(p.get('name') or ''), str(p.get('arguments') or p.get('input') or '')
        files = PATCH.findall(arg)
        for f in files:  # one edit per patched file, so Codex edits count like Claude edits
            s['tools'].append((t, 'apply_patch', f.strip()))
        if not files:
            s['tools'].append((t, name, arg[:2000]))


def parse(path, tool, handler, since, seen):
    s = new_session(tool)
    with open(path, encoding='utf-8', errors='replace') as f:
        for line in f:
            try:
                d = json.loads(line)
                if isinstance(d, dict):
                    handler(s, d, since, seen)
            except Exception:
                continue
    return s


def load(now):
    home = os.path.expanduser('~')
    claude = os.environ.get('CLAUDE_CONFIG_DIR') or os.path.join(home, '.claude')
    codex = os.environ.get('CODEX_HOME') or os.path.join(home, '.codex')
    since, seen, sessions = now - DAYS * 86400, set(), []
    files = [(f, 'claude_code', claude_line) for f in glob.glob(os.path.join(claude, 'projects/*/*.jsonl'))]
    for sub in ('sessions', 'archived_sessions'):
        files += [(f, 'codex', codex_line) for f in glob.glob(os.path.join(codex, sub, '**/*.jsonl'), recursive=True)]
    files = sorted((os.path.getmtime(f), f, tool, h) for f, tool, h in files)
    for k, (mt, f, tool, h) in enumerate(files):
        if mt >= since:
            s = parse(f, tool, h, since, seen)
            if s['prompts'] or s['ev']:
                sessions.append(s)
        if k % 200 == 199:
            print(f'read {k + 1} of {len(files)} files', file=sys.stderr)
    # Codex keeps a prompt-only history; use it for sessions without a session file (no timing for those)
    hist, have = defaultdict(list), {s['id'] for s in sessions}
    try:
        with open(os.path.join(codex, 'history.jsonl'), encoding='utf-8', errors='replace') as f:
            for line in f:
                try:
                    d = json.loads(line)
                    t, sid, txt = float(d['ts']), str(d['session_id']), str(d['text']).strip()
                    if t >= since and sid not in have and txt:
                        hist[sid].append((t, txt, ''))
                except Exception:
                    continue
    except OSError:
        pass
    for ps in hist.values():
        s = new_session('codex')
        s.update(ep='codex-tui', prompts=sorted(ps))
        sessions.append(s)
    # the same prompt logged twice in the same second by two transcripts: keep the first
    dup = set()
    for s in sorted(sessions, key=lambda s: s['prompts'][0][0] if s['prompts'] else INF):
        keep = []
        for p in s['prompts']:
            k = (int(p[0]), p[1][:200])
            if k not in dup:
                dup.add(k)
                keep.append(p)
        s['prompts'] = keep
    return sessions


def med(xs):
    return statistics.median(xs) if xs else None


def pct(xs, q):
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(len(xs) * q))] if xs else None


def share(a, b):
    return a / b if b else None


def go_ahead(txt):
    w = re.sub(r"[^a-z ]", ' ', txt.lower()).split()
    if not w or len(w) > 4:
        return None
    if set(w) <= SHIP | FILL and set(w) & SHIP:
        return 'ship'
    if set(w) <= CONT | FILL and set(w) & CONT:
        return 'cont'
    return None


def clip(a, b, iv, starts):
    """Length of [a, b] that falls inside the sorted intervals iv."""
    i, tot = max(0, bisect.bisect_right(starts, a) - 1), 0
    while i < len(iv) and iv[i][0] < b:
        tot += max(0, min(b, iv[i][1]) - max(a, iv[i][0]))
        i += 1
    return tot


def measure(sessions):
    for s in sessions:
        s['headless'] = SURFACE.get(s['ep']) == 'headless'
    inter = [s for s in sessions if not s['headless'] and s['prompts']]
    P = sorted((p[0], i, p[1]) for i, s in enumerate(inter) for p in s['prompts'])  # (time, session, text)
    n = len(P)
    m = dict(version=VERSION, window_days=DAYS, prompts=n, sessions=len(inter),
             headless_sessions=sum(s['headless'] for s in sessions))
    if n < 2:
        return m, []
    times = [p[0] for p in P]
    day = lambda t: time.strftime('%Y-%m-%d', time.localtime(t))
    days = defaultdict(list)  # day -> indexes into P
    for i, p in enumerate(P):
        days[day(p[0])].append(i)
    per_day_sessions = {d: len({P[i][1] for i in v}) for d, v in days.items()}
    m['active_days'] = len(days)
    m['prompts_per_day_median'] = med([len(v) for v in days.values()])
    m['sessions_per_day_median'] = med(list(per_day_sessions.values()))

    # active periods: runs of prompts less than ACTIVE apart
    iv, a, b = [], times[0], times[0]
    for t in times[1:]:
        if t - b > ACTIVE:
            iv.append((a, b + ACTIVE))
            a = t
        b = t
    iv.append((a, b + ACTIVE))
    starts = [x[0] for x in iv]

    # per prompt: the agent runs until its last event before the next prompt (or wake-up), then waits
    runs, turn, wait, work_active, work_all = [], [], 0, 0, 0
    for i, s in enumerate(inter):
        ev, ps, wakes = sorted(s['ev']), [p[0] for p in s['prompts']], sorted(s['wakes'])
        if not ev:
            continue
        for k, t in enumerate(ps):
            nxt = ps[k + 1] if k + 1 < len(ps) else INF
            w = bisect.bisect_right(wakes, t)
            stop = min(nxt, wakes[w]) if w < len(wakes) else nxt
            j = bisect.bisect_left(ev, stop) - 1
            end = ev[j] if j >= 0 and ev[j] > t else t
            if end == t:
                continue
            runs.append((t, end, i))
            turn.append(end - t)
            work_active += clip(t, end, iv, starts)
            work_all += end - t
            if stop == nxt and nxt < INF:
                wait += clip(end, nxt, iv, starts)
    m['wait_share'] = share(wait, wait + work_active)
    m['unattended_run_share'] = share(work_all - work_active, work_all)
    m['turn_seconds_median'], m['turn_seconds_p90'] = med(turn), pct(turn, .9)

    runs.sort()
    conc, same_cwd, near, live, r = [], 0, [], [], 0
    for t, i, _ in P:
        while r < len(runs) and runs[r][0] <= t:
            live.append(runs[r])
            r += 1
        live = [x for x in live if x[1] > t]
        others = {x[2] for x in live if x[2] != i}
        conc.append(1 + len(others))
        same_cwd += bool(inter[i]['cwd']) and any(inter[o]['cwd'] == inter[i]['cwd'] for o in others)
        lo, hi = bisect.bisect_left(times, t - 1800), bisect.bisect_right(times, t + 1800)
        near.append(len({p[1] for p in P[lo:hi]}))
    m['agents_running_median'], m['agents_running_p90'] = med(conc), pct(conc, .9)
    m['sessions_within_hour_median'] = med(near)
    m['same_checkout_share'] = share(same_cwd, n)

    pairs = list(zip(P, P[1:]))
    m['gap_seconds_median'] = med([b[0] - a[0] for a, b in pairs if b[0] - a[0] < 1800])
    m['switch_share'] = share(sum(a[1] != b[1] and b[0] - a[0] < 120 for a, b in pairs), n - 1)
    visits = [1]
    for a, b in pairs:
        if a[1] == b[1]:
            visits[-1] += 1
        else:
            visits.append(1)
    m['single_prompt_visit_share'] = share(visits.count(1), len(visits))

    ga = [go_ahead(p[2]) for p in P]
    orient = [bool(ORIENT.search(p[2])) and len(p[2]) < 200 for p in P]
    m['go_ahead_ship_share'] = share(ga.count('ship'), n)
    m['go_ahead_continue_share'] = share(ga.count('cont'), n)
    m['orientation_per_100'] = 100 * sum(orient) / n
    m['prompt_chars_median'] = med([len(p[2]) for p in P])
    for k in ('interrupts', 'compactions', 'clears'):
        m[f'{k}_per_100'] = 100 * sum(s[k] for s in inter) / n

    # first third versus last third of each day with at least 9 prompts
    for name, part in (('early', lambda v: v[:len(v) // 3]), ('late', lambda v: v[-(len(v) // 3):])):
        idx = [i for v in days.values() if len(v) >= 9 for i in part(v)]
        m[f'{name}_prompt_chars_median'] = med([len(P[i][2]) for i in idx])
        m[f'{name}_continue_share'] = share(sum(ga[i] == 'cont' for i in idx), len(idx))
        m[f'{name}_orientation_per_100'] = 100 * sum(orient[i] for i in idx) / len(idx) if idx else None

    # sessions: tracking, delegation, scoping
    c, spawns, first_len, before_edit = Counter(), [], [], []
    out = defaultdict(lambda: [0, 0, 0])
    for s in inter:
        base = {x.split('__')[-1] for _, x, _ in s['tools']}
        notes = [t for t, x, a in s['tools'] if x in EDIT_TOOLS and NOTES.search(a)]
        edits = [t for t, x, a in s['tools'] if x in EDIT_TOOLS and not NOTES.search(a)]
        plans = [t for t, x, _ in s['tools'] if x == 'ExitPlanMode']
        first_edit = min(edits) if edits else INF
        c['todo_tool'] += bool(base & TODO_TOOLS)
        c['notes_file'] += bool(notes)
        c['tracker'] += any((x.startswith('mcp__') and TRACKER.search(x)) or (x in SHELL_TOOLS and TRACKER_CMD.search(a)) for _, x, a in s['tools'])
        c['overview'] += 'Artifact' in base or any(x in EDIT_TOOLS and a.endswith('.html') for _, x, a in s['tools'])
        c['loop'] += bool(base & LOOP_TOOLS) or s['loop_cmd'] > 0
        c['worktree'] += bool(re.search(r'worktree|conductor/workspaces', s['cwd']))
        k = sum(x in SPAWN_TOOLS for _, x, _ in s['tools'])
        if k:
            spawns.append(k)
        first_len.append(len(s['prompts'][0][1]))
        if edits:
            before_edit.append(sum(p[0] < first_edit for p in s['prompts']))
            c['with_edit'] += 1
            c['plan_first'] += any(t < first_edit for t in plans + notes) or bool(PLAN_ASK.search(s['prompts'][0][1]))
        for t, x, a in s['tools']:
            if x in SHELL_TOOLS:
                o = out[day(t)]
                o[0] += len(re.findall(r'\bgit commit\b', a))
                o[1] += len(re.findall(r'\bgit push\b', a))
                o[2] += len(re.findall(r'\bgh pr (create|merge)\b', a))
    S = len(inter)
    for k in ('todo_tool', 'notes_file', 'tracker', 'overview', 'loop', 'worktree'):
        m[f'{k}_session_share'] = share(c[k], S)
    m['plan_first_share'] = share(c['plan_first'], c['with_edit'])
    m['prompts_before_first_edit_median'] = med(before_edit)
    m['first_prompt_chars_median'], m['first_prompt_chars_p90'] = med(first_len), pct(first_len, .9)
    m['subagent_session_share'] = share(len(spawns), S)
    m['subagents_per_fanout_session_median'] = med(spawns)
    m['subagents_per_session'] = share(sum(spawns), S)
    m['headless_session_share'] = share(m['headless_sessions'], len(sessions))
    for j, k in enumerate(('commits', 'pushes', 'prs')):
        m[f'{k}_per_day_median'] = med([out[d][j] for d in days])

    # within person: days with few versus many sessions
    cut = med(list(per_day_sessions.values()))
    for name, pick in (('lowpar', lambda k: k <= cut), ('highpar', lambda k: k > cut)):
        ds = [d for d in days if pick(per_day_sessions[d])]
        idx = [i for d in ds for i in days[d]]
        m[f'{name}_days'] = len(ds)
        m[f'{name}_prompts_per_day'] = share(len(idx), len(ds))
        m[f'{name}_commits_per_day'] = share(sum(out[d][0] for d in ds), len(ds))
        m[f'{name}_orientation_per_100'] = 100 * sum(orient[i] for i in idx) / len(idx) if idx else None

    modes, surf, tool = Counter(), Counter(), Counter()
    for s in inter:
        modes.update(s['modes'])
        surf[SURFACE.get(s['ep'], 'other')] += len(s['prompts'])
        tool[s['tool']] += len(s['prompts'])
    for k in ('terminal', 'app', 'ide', 'orchestrator', 'other'):
        m[f'surface_{k}_share'] = share(surf[k], n)
    for k in ('claude_code', 'codex'):
        m[f'tool_{k}_share'] = share(tool[k], n)
    tm = sum(modes.values())
    m['mode_ask_share'] = share(modes['default'] + modes['plan'], tm)
    m['mode_auto_share'] = share(tm - modes['default'] - modes['plan'], tm)

    pool = [dict(id=f'p{i}', prev=p[2], text=p[1][:1500]) for i, p in
            enumerate(p for s in inter for p in s['prompts'])]
    return m, random.Random(42).sample(pool, min(100, len(pool)))


def rounded(k, v):
    """Coarsen for sharing: shares to 5%, small counts hidden, other numbers to 2 digits."""
    if v is None:
        return None
    if isinstance(v, (bool, str)) or not math.isfinite(v):
        raise ValueError(f'{k}: not a number')
    if k.endswith('_share'):
        return round(v * 20) / 20
    if k in COUNTS and 0 < v < 5:
        return 'lt5'
    return float(f'{v:.2g}')


def validate(d):
    """The only gate to share.json. The collector applies the same rules."""
    if not isinstance(d, dict) or not d:
        raise ValueError('not an object')
    for k, v in d.items():
        if k not in KEYS:
            raise ValueError(f'unknown key {k!r}')
        if v is None:
            continue
        if k == 'sid':
            ok = isinstance(v, str) and re.fullmatch(r'[0-9a-f]{16}', v) is not None
        elif isinstance(v, str):
            ok = v in QUESTIONS[k][1] if k in QUESTIONS else (v == 'lt5' and k in COUNTS)
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or not math.isfinite(v) or not 0 <= v <= 1e7 or k in QUESTIONS:
            ok = False
        elif k.endswith('_share'):
            ok = v <= 1 and abs(v * 20 - round(v * 20)) < 1e-9
        else:
            ok = float(f'{v:.2g}') == v
        if not ok:
            raise ValueError(f'bad value for {k}')
    return d


def read_json(name, default=None):
    try:
        with open(f'{OUT}/{name}', encoding='utf-8') as f:
            return json.load(f)
    except OSError:
        if default is None:
            sys.exit(f'{OUT}/{name} is missing. Run `python3 measure.py` first.')
        return default


def answers():
    a = read_json('answers.json', {})
    return {k: v for k, v in a.items() if k in QUESTIONS and v in QUESTIONS[k][1]} if isinstance(a, dict) else {}


def pending(ans):
    """Next question key, 'report' when the headline report has to come first, or None when done."""
    for k in QUESTIONS:
        if k not in ans:
            return k if k in PRE or os.path.exists(f'{OUT}/report.html') else 'report'
    return None


def ask():
    ans = answers()
    k = pending(ans)
    if k == 'report':
        print('The guesses are in. Now run: python3 measure.py report')
    elif k is None:
        print('All questions answered. Run: python3 measure.py report   (writes the full report)')
    else:
        text, choices = QUESTIONS[k]
        w = read_json('metrics.json').get('wait_share')
        print(f'Question {list(QUESTIONS).index(k) + 1} of {len(QUESTIONS)}\n')
        print(text.format(wait=f'{w:.0%}' if w is not None else 'part') + '\n')
        for i, c in enumerate(choices, 1):
            print(f'  {i}. {LABEL.get(c, c.replace("_", " "))}')
        print('\nShow this to the person word for word. Then run: python3 measure.py answer <the number they typed>')


def answer(arg):
    ans = answers()
    k = pending(ans)
    if k in (None, 'report'):
        sys.exit('No question is open. Run: python3 measure.py ask')
    choices = QUESTIONS[k][1]
    if not arg.isdigit() or not 1 <= int(arg) <= len(choices):
        sys.exit(f'Answer with a number from 1 to {len(choices)}.')
    ans[k] = choices[int(arg) - 1]
    with open(f'{OUT}/answers.json', 'w') as f:
        json.dump(ans, f, indent=1)
    print('saved. Next: python3 measure.py ask')


HEAD = ['wait_share', 'turn_seconds_median', 'gap_seconds_median', 'sessions_within_hour_median',
        'single_prompt_visit_share', 'commits_per_day_median']
BAND = {'under_25': (0, 25), 'p25_50': (25, 50), 'p50_75': (50, 75), 'over_75': (75, 100),
        'n1': (1, 1), 'n2': (2, 2), 'n3_4': (3, 4), 'n5_7': (5, 7), 'n8_plus': (8, 99)}
SHORT = {'guess_wait': 'Guess: agents waiting', 'guess_sessions': 'Guess: sessions per hour', 'sr_drain': 'Drain versus coding by hand',
         'sr_drain_cause': 'What drains most', 'sr_tasks_live': 'Where tasks live', 'rx_meanwhile': 'While an agent waits',
         'sr_scoping': 'Before a larger task', 'sr_loops': 'Loops and schedules', 'sr_unlogged': 'Work outside local logs'}
TASKS = {'head': 'in your head', 'conversation': 'in the conversation', 'agent_todo': "in the agent's todo list",
         'repo_file': 'in a file in the repo', 'issue_tracker': 'in an issue tracker', 'notes_or_paper': 'in notes or on paper',
         'overview_page': 'on an overview page'}
CSS = '''
:root{--bg:#fff;--alt:#f5f5f7;--fg:#1d1d1f;--mut:#6e6e73;--line:#d2d2d7;--acc:#0071e3;--soft:#b9d7f7;--g1:#0071e3;--g2:#bf5af2}
@media (prefers-color-scheme:dark){:root{--bg:#000;--alt:#161617;--fg:#f5f5f7;--mut:#a1a1a6;--line:#424245;--acc:#2997ff;--soft:#1d4a7a;--g1:#2997ff;--g2:#ff6bcb}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--fg);font:17px/1.47 -apple-system,BlinkMacSystemFont,"Helvetica Neue",system-ui,sans-serif;-webkit-font-smoothing:antialiased;text-align:center}
section{padding:6rem 1.5rem}section.alt{background:var(--alt)}
.w{max-width:52rem;margin:0 auto}
.eb{font-size:1.05rem;font-weight:600;color:var(--acc);margin-bottom:.6rem}
h1{font-size:clamp(2.6rem,8vw,5rem);line-height:1.05;letter-spacing:-.03em;margin:0 auto 1.2rem;max-width:16ch}
h1 em,.hero b{font-style:normal;background:linear-gradient(120deg,var(--g1),var(--g2));-webkit-background-clip:text;background-clip:text;color:transparent}
h2{font-size:clamp(1.9rem,5vw,3rem);line-height:1.1;letter-spacing:-.025em;margin:0 auto 3rem;max-width:22ch}
p{color:var(--mut);max-width:34rem;margin:.5rem auto}
.row{display:flex;flex-wrap:wrap;justify-content:center;gap:3rem}
.row div{flex:0 1 9.5rem}
.row b{display:block;font-size:clamp(2.8rem,7vw,4rem);font-weight:600;line-height:1.1;letter-spacing:-.03em}
.row span{display:block;color:var(--mut);font-size:.95rem;margin-top:.4rem}
.split{display:flex;height:14px;border-radius:7px;overflow:hidden;max-width:34rem;margin:3rem auto .7rem;background:var(--soft)}
.split i{background:var(--acc)}
.legend{display:flex;justify-content:space-between;max-width:34rem;margin:0 auto;color:var(--mut);font-size:.9rem}
.track{position:relative;height:14px;border-radius:7px;background:var(--line);max-width:34rem;margin:1.2rem auto .7rem}
.track i{position:absolute;top:0;height:100%;border-radius:7px;background:var(--soft)}
.track u{position:absolute;top:-5px;width:24px;height:24px;margin-left:-12px;border-radius:50%;background:var(--acc);border:3px solid var(--alt)}
.bars{max-width:38rem;margin:0 auto;text-align:left}
.bars h3{font-size:1rem;font-weight:600;margin:2rem 0 .5rem}
.bar{display:grid;grid-template-columns:7.5rem 1fr 4rem;align-items:center;gap:.8rem;margin:.45rem 0;color:var(--mut);font-size:.95rem}
.bar i{height:14px;border-radius:7px;background:var(--acc)}.bar i.q{background:var(--soft)}
.bar em{font-style:normal;font-weight:600;color:var(--fg);text-align:right;font-variant-numeric:tabular-nums}
dl{max-width:38rem;margin:0 auto;text-align:left}
dl div{display:flex;justify-content:space-between;gap:1.5rem;padding:.9rem 0;border-bottom:1px solid var(--line)}
dt{color:var(--mut)}dd{margin:0;font-weight:600;text-align:right}
footer{padding:3rem 1.5rem;color:var(--mut);font-size:.85rem}
'''


def show(k, v):
    if v is None:
        return 'n/a'
    if k.endswith('_share'):
        return f'{v:.0%}'
    if 'seconds' in k:
        return f'{v:.0f}s'
    return f'{v:,.1f}'.rstrip('0').rstrip('.')


def report():
    m, ans = read_json('metrics.json'), answers()
    if any(k not in ans for k in PRE):
        sys.exit('Ask the first questions before the report. Run: python3 measure.py ask')
    full = pending(ans) is None and os.path.exists(f'{OUT}/report.html')
    g = m.get
    label = lambda v: LABEL.get(v, v.replace('_', ' '))
    n = [0]

    def sec(eyebrow, headline, body):
        n[0] += 1
        return (f'<section class="{"alt" if n[0] % 2 else ""}"><div class="w"><div class="eb">{eyebrow}</div>'
                f'<h2>{html.escape(headline)}</h2>{body}</div></section>')

    def row(*items):  # (key, caption)
        return '<div class="row">' + ''.join(f'<div><b>{show(k, g(k))}</b><span>{c}</span></div>' for k, c in items) + '</div>'

    def bars(rows):  # (label, value, text, quiet?)
        top = max([v for _, v, _, _ in rows if v] or [1])
        return ''.join(f'<div class="bar"><span>{a}</span><i class="{"q" if q else ""}" style="width:{100 * (v or 0) / top:.0f}%"></i>'
                       f'<em>{t}</em></div>' for a, v, t, q in rows)

    def verdict(guess, value):
        lo, hi = BAND[guess]
        return 'Spot on.' if lo <= value <= hi else 'More than you thought.' if value > hi else 'Less than you thought.'

    w, turn, gap = g('wait_share'), g('turn_seconds_median'), g('gap_seconds_median')
    out = '<section class="hero"><div class="w"><div class="eb">Your Limiting Factor</div>'
    if w is not None:
        head = f'Your agents wait for you <em>{w:.0%}</em> of the time.' if w >= .5 else f'Your agents are busy <em>{1 - w:.0%}</em> of the time.'
        out += (f'<h1>{head}</h1><p>While you are active, this is how long a finished agent sits until your next prompt. '
                f'Reading its result counts as waiting.</p><div class="split"><i style="width:{100 - 100 * w:.0f}%"></i></div>'
                f'<div class="legend"><span>working {1 - w:.0%}</span><span>waiting {w:.0%}</span></div>')
    else:
        out += '<h1>Not enough timing data yet.</h1>'
    out += f'<p>{g("prompts", 0):,} prompts · {g("sessions", 0):,} sessions · {g("active_days", 0)} active days</p></div></section>'

    if w is not None:
        lo, hi = BAND[ans['guess_wait']]
        s = g('sessions_within_hour_median') or 0
        out += sec('Guess versus reality', verdict(ans['guess_wait'], 100 * w),
                   f'<div class="track"><i style="left:{lo}%;width:{hi - lo}%"></i><u style="left:{100 * w:.0f}%"></u></div>'
                   f'<div class="legend"><span>your guess: {label(ans["guess_wait"])}</span><span>measured: {w:.0%}</span></div>'
                   f'<p style="margin-top:3rem">Sessions in a typical hour: you guessed {label(ans["guess_sessions"])}, '
                   f'measured {show("", s)}. {verdict(ans["guess_sessions"], s)}</p>')
    if turn is not None and gap is not None:
        out += sec('Rhythm', f'An agent works {turn:.0f} seconds. Your next prompt comes {gap:.0f} seconds after the last.',
                   row(('turn_seconds_median', 'typical agent turn'), ('gap_seconds_median', 'between two prompts'),
                       ('sessions_within_hour_median', 'sessions per hour'), ('single_prompt_visit_share', 'visits with a single prompt')))
    if not full:
        out += sec('Next', 'Six short questions unlock the rest.', '<p>Busy days against quiet days, steering, keeping track, scoping, delegation.</p>')
    else:
        lp, hp, lc, hc = g('lowpar_prompts_per_day'), g('highpar_prompts_per_day'), g('lowpar_commits_per_day'), g('highpar_commits_per_day')
        lo_, ho = g('lowpar_orientation_per_100'), g('highpar_orientation_per_100')
        if lp and hp:
            head = f'Busy days: {hp / lp:.1f}× the prompts' + (f', {hc / lc:.1f}× the commits.' if lc and hc else '.')
            body = '<div class="bars"><h3>Prompts per day</h3>' + bars([('quiet day', lp, show('', lp), 1), ('busy day', hp, show('', hp), 0)])
            body += '<h3>Commits per day</h3>' + bars([('quiet day', lc, show('', lc), 1), ('busy day', hc, show('', hc), 0)])
            body += '<h3>"Where are we?" per 100 prompts</h3>' + bars([('quiet day', lo_, show('', lo_), 1), ('busy day', ho, show('', ho), 0)])
            out += sec('Busy days, quiet days', head, body + '</div><p>A busy day has more sessions than your median day.</p>')
        go = (g('go_ahead_ship_share') or 0) + (g('go_ahead_continue_share') or 0)
        out += sec('Steering', f'1 in {round(1 / go)} prompts is a bare go-ahead.' if go else 'You rarely send a bare go-ahead.',
                   row(('go_ahead_ship_share', '"commit", "push", "merge"'), ('go_ahead_continue_share', '"yes", "continue"'),
                       ('interrupts_per_100', 'interrupts per 100 prompts'), ('same_checkout_share', 'prompts while another agent runs in the same checkout')))
        track = [('agent todo list', 'todo_tool_session_share'), ('issue tracker', 'tracker_session_share'),
                 ('overview page', 'overview_session_share'), ('notes file', 'notes_file_session_share')]
        out += sec('Keeping track', f'You say your tasks live {TASKS[ans["sr_tasks_live"]]}.',
                   '<div class="bars"><h3>Share of sessions that use</h3>' + bars([(a, g(k), show(k, g(k)), 0) for a, k in track])
                   + f'</div><p>{show("", g("orientation_per_100"))} of every 100 prompts ask where things stand or what is next.</p>')
        plan = g('plan_first_share')
        out += sec('Scoping', f'{plan:.0%} of your sessions start with a plan.' if plan is not None else 'How you start',
                   row(('first_prompt_chars_median', 'characters in a typical first prompt'), ('first_prompt_chars_p90', 'characters in a long one'),
                       ('prompts_before_first_edit_median', 'prompts before the first edit')))
        sub = g('subagent_session_share')
        out += sec('Delegation', f'Up to {show("", g("agents_running_p90"))} agents at once. {sub:.0%} of sessions fan out.' if sub is not None else 'Delegation',
                   row(('agents_running_median', 'agents running, typically'), ('subagents_per_fanout_session_median', 'subagents per fan-out session'),
                       ('unattended_run_share', 'of agent work while you are away'), ('headless_session_share', 'of sessions run without you typing')))
        codes = read_json('codes.json', {})
        codes = [v for v in codes.values() if v in CODEBOOK] if isinstance(codes, dict) else []
        if codes:
            cnt = sorted(((codes.count(c), c) for c in CODEBOOK if c != 'none'), reverse=True)
            out += sec('Friction', f'Most common friction: {label(cnt[0][1])}.',
                       '<div class="bars">' + bars([(label(c), k, f'{100 * k / len(codes):.0f}%', 0) for k, c in cnt])
                       + f'</div><p>Labelled sample of {len(codes)} prompts.</p>')
        out += sec('Your answers', 'What you told us.',
                   '<dl>' + ''.join(f'<div><dt>{SHORT[k]}</dt><dd>{label(v)}</dd></div>' for k, v in ans.items()) + '</dl>')
    with open(f'{OUT}/report.html', 'w', encoding='utf-8') as f:
        f.write('<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>Your Limiting Factor</title><style>{CSS}</style>{out}'
                '<footer>Yours only. This file never left your machine.</footer></html>')
    print(json.dumps(dict(report=os.path.abspath(f'{OUT}/report.html'), full=full,
                          numbers={k: show(k, g(k)) for k in HEAD}), indent=1))
    print('Next: python3 measure.py finish' if full else 'Next: python3 measure.py ask')


def finish():
    if os.path.exists(f'{OUT}/share.json'):
        os.remove(f'{OUT}/share.json')
    m, ans = read_json('metrics.json'), answers()
    if any(k not in ans for k in PRE):
        sys.exit('Ask the first questions before finishing. Run: python3 measure.py ask')
    d = {k: rounded(k, m[k]) for k in m if k in KEYS}
    d.update(ans)
    try:
        with open(f'{OUT}/sid') as f:
            d['sid'] = f.read().strip()
    except OSError:
        sys.exit('lf/sid is missing. Run `python3 measure.py` first.')
    if os.path.exists(f'{OUT}/codes.json'):
        codes, problems = read_json('codes.json'), []
        try:
            with open(f'{OUT}/sample.jsonl', encoding='utf-8') as f:
                ids = {json.loads(line)['id'] for line in f}
        except OSError:
            ids = set(codes) if isinstance(codes, dict) else set()  # sample already removed by an earlier finish
        if not isinstance(codes, dict) or not codes:
            problems.append('codes.json must be an object: {"p12": "correction", ...}')
        else:
            bad = [k for k, v in codes.items() if k not in ids or v not in CODEBOOK]
            if bad:
                problems.append(f'codes.json: {len(bad)} entries with an unknown id or code, e.g. {bad[:3]}')
            if len(set(codes) & ids) < 0.9 * len(ids):
                problems.append(f'codes.json: only {len(set(codes) & ids)} of {len(ids)} sample entries labelled')
        if problems:
            sys.exit('Not written. Fix these and run finish again:\n- ' + '\n- '.join(problems))
        d['coded_n'] = rounded('coded_n', len(codes))
        for c in CODEBOOK:
            d[f'code_{c}_per_100'] = rounded('', 100 * list(codes.values()).count(c) / len(codes))
        if os.path.exists(f'{OUT}/sample.jsonl'):
            os.remove(f'{OUT}/sample.jsonl')  # raw prompts: not needed any more
    with open(f'{OUT}/share.json', 'w') as f:
        json.dump(validate(d), f, indent=1)
    print(json.dumps(d, indent=1))
    left = [k for k in QUESTIONS if k not in ans]
    print(f'{len(left)} questions still open. Run finish again after them to add the answers.' if left else 'Complete.')


def selftest():
    assert go_ahead('Commit and push!') == 'ship' and go_ahead('yes, go ahead') == 'cont' and go_ahead('fix the bug') is None
    assert rounded('x_share', .78) == .8 and rounded('sessions', 3) == 'lt5' and rounded('gap', 59.4) == 59.0
    s = new_session('claude_code')
    s.update(ep='cli', cwd='/x', prompts=[(1000, 'do it', ''), (1100, 'where are we', '')], ev=[1040, 1160],
             tools=[(1010, 'Write', '/x/PLAN.md'), (1030, 'Edit', '/x/a.py')])
    s2 = new_session('codex')
    s2.update(ep='codex-tui', cwd='/x', prompts=[(1020, 'yes', ''), (1020, 'yes', '')], ev=[1090])
    m, sample = measure([s, s2])
    assert m['prompts'] == 4 and m['turn_seconds_median'] == 60 and m['plan_first_share'] == 1, m
    assert m['agents_running_median'] == 1.5 and m['same_checkout_share'] == .5, m
    assert set(m) <= set(KEYS), set(m) - set(KEYS)
    validate({k: rounded(k, v) for k, v in m.items()})
    for bad in ({'note': 1}, {'prompts': 'free text'}, {'wait_share': .83}, {'prompts': 3707}, {'sr_drain': 'lt5'},
                {'prompts': float('nan')}, {'sr_drain': 3}, {'sid': 'Jane Doe'}):
        try:
            validate(bad)
        except ValueError:
            continue
        raise SystemExit(f'validator accepted {bad}')
    s3 = new_session('claude_code')
    for line in ('[1]', '"x"', '{"type":"user","timestamp":"2030-01-01T00:00:00Z","message":"str"}',
                 '{"type":"assistant","timestamp":"2030-01-01T00:00:00Z","message":{"content":[{"type":"tool_use","name":null,"input":"x"}]}}'):
        d = json.loads(line)
        if isinstance(d, dict):
            claude_line(s3, d, 0, set())
    here = os.path.dirname(os.path.abspath(__file__))
    if os.path.exists(os.path.join(here, 'worker/schema.json')):
        with open(os.path.join(here, 'worker/schema.json')) as f:
            assert json.load(f) == SCHEMA, 'worker/schema.json is stale: python3 measure.py schema > worker/schema.json'
    print('ok')


if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else ''
    if cmd == 'ask':
        ask()
    elif cmd == 'answer':
        answer(sys.argv[2] if len(sys.argv) > 2 else '')
    elif cmd == 'report':
        report()
    elif cmd == 'codebook':
        print(json.dumps(CODEBOOK, indent=1))
    elif cmd == 'schema':
        print(json.dumps(SCHEMA, indent=1))
    elif cmd == 'finish':
        finish()
    elif cmd == 'selftest':
        selftest()
    elif cmd in ('', 'sample'):
        os.makedirs(OUT, exist_ok=True)
        with open(f'{OUT}/.gitignore', 'w') as f:
            f.write('*\n')  # this folder can hold raw prompts: never commit it
        m, sample = measure(load(time.time()))
        if cmd == 'sample':
            with open(f'{OUT}/sample.jsonl', 'w', encoding='utf-8') as f:
                f.writelines(json.dumps(x) + '\n' for x in sample)
            print(f'{len(sample)} prompts written to {OUT}/sample.jsonl')
        else:
            with open(f'{OUT}/metrics.json', 'w') as f:
                json.dump(m, f, indent=1)
            if not os.path.exists(f'{OUT}/sid'):  # random id, only used to join a later upload to the first one
                with open(f'{OUT}/sid', 'w') as f:
                    f.write(secrets.token_hex(8))
            for old in ('answers.json', 'report.html', 'share.json', 'codes.json', 'sample.jsonl'):
                if os.path.exists(f'{OUT}/{old}'):
                    os.remove(f'{OUT}/{old}')
            print('done. Do not open lf/metrics.json yet. Next: python3 measure.py ask')
    else:
        sys.exit(__doc__)
