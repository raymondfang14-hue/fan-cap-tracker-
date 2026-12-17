"""Automatic Draft page refresh: reads the public sources that serve plain pages to scripts and writes
data/draft_auto.json, which data/build_draft.py lays over its hand-kept rows. Run by tools/refresh.sh daily
(GitHub Actions), then data/build_draft.py. Run by hand:  python3 -I tools/draft_refresh.py [walter|declared|stats ...] [--dry]

  WalterFootball 2027 big board   rank for every prospect on the list (w), and the board's update date
  NFL.com underclassmen tracker   who has declared for the draft (dec)
  cfbstats.com player pages       2026 season totals for every prospect with a cfbstats player id (st)

Each source is all or nothing: if a page fails to load or parses to fewer rows than a sanity floor, that
source keeps its last good values in data/draft_auto.json and the run prints FAILED for it (exit code 1
only if every source failed). Nothing here invents a rank or a stat.

Not automated, on purpose: the NFL Draft Buzz board blocks automated requests (its ranks stay with the
weekly Claude task); players announcing a return to school need a named report and judgment (news sweep,
RETURNING in build_draft.py); new names on a board need size, school and ids (printed here as leads).
Requests identify themselves as PlainStatsBot and go one at a time with a pause between them.
"""
import ast, datetime, html, json, pathlib, re, sys, time, unicodedata, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
OUT = ROOT / 'data' / 'draft_auto.json'
UA = 'PlainStatsBot/1.0 (+https://www.plainstatsnfl.com/about)'
WALTER = 'https://walterfootball.com/nfldraftbigboard2027.php'
NFLCOM = 'https://www.nfl.com/news/2027-nfl-draft-underclassmen-tracker-which-college-football-players-intend-to-enter'
CFB = 'https://cfbstats.com/2026/player/{tid}/{pid}/index.html'
DRY = '--dry' in sys.argv


def fetch(url, tries=3):
    for k in range(tries):
        try:
            req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'text/html'})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode('utf-8', 'replace')
        except Exception as e:  # network errors are reported by the caller
            err = e
            time.sleep(3 * (k + 1))
    raise err


def norm(n):
    n = unicodedata.normalize('NFKD', html.unescape(n)).encode('ascii', 'ignore').decode().lower()
    n = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b\.?', ' ', n)
    return re.sub(r'[^a-z]', '', n)


def last(n):
    w = [x for x in n.split() if not re.match(r'(Jr|Sr|II|III|IV|V)\.?$', x)]
    return norm(w[-1])


# board spellings that differ from ours: board name -> our name
ALIAS = {'gregoryjohnson': 'gregjohnson', 'ezekielberry': 'zekeberry'}


def load_rows():
    """Our prospects: (key, name, school code, cfbstats tid, pid) from build_draft.py's P and SCHOOLS."""
    sys.path.insert(0, str(ROOT / 'data'))
    src = (ROOT / 'data' / 'build_draft.py').read_text()
    ns = {}
    # P and SCHOOLS are plain literals; evaluate just those two assignments
    for var in ('P', 'SCHOOLS'):
        m = re.search(r'^' + var + r' = (\[|\{)', src, re.M)
        depth, i = 0, m.end() - 1
        for j in range(i, len(src)):
            depth += src[j] in '[{' and 1 or src[j] in ']}' and -1 or 0
            if depth == 0:
                ns[var] = ast.literal_eval(src[i:j + 1])
                break
    return ns['P'], ns['SCHOOLS']


def walter(P, SCHOOLS):
    t = fetch(WALTER)
    upd = re.search(r'Updated\s+([A-Z][a-z]{2})\.?\s+(\d{1,2})', t)
    pos = [(m.start(), int(m.group(1))) for m in re.finditer(r'<b>\s*(\d+)\.\s*</b>', t)]
    board = []
    for k, (st, r) in enumerate(pos):
        seg = re.sub(r'<!--.*?-->', '', t[st:pos[k + 1][0] if k + 1 < len(pos) else st + 3000], flags=re.S)
        m = re.search(r'</div>\s*<div[^>]*>\s*<b>(.*?)</b>', seg, re.S)
        if not m:
            continue
        txt = re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', m.group(1)))).strip().rstrip('.')
        parts = [x.strip() for x in txt.split(',')]
        if len(parts) >= 3:
            board.append((r, parts[0], parts[1], ', '.join(parts[2:])))
    if len(board) < 80 or board[0][0] != 1:
        raise ValueError(f'WalterFootball board parsed to {len(board)} rows')
    ours = {norm(n): k for (k, n, *_r) in P}
    by_last = {}
    for (k, n, grp, sch, *_r) in P:
        by_last.setdefault((last(n), SCHOOLS[sch][0].lower()), []).append(k)
    ranks, leads = {}, []
    for r, n, p, school in board:
        key = ours.get(ALIAS.get(norm(n), norm(n)))
        if not key:  # same last name at the same school, and only one such prospect
            c = by_last.get((last(n), school.lower()), [])
            key = c[0] if len(c) == 1 else None
        if key and key not in ranks:
            ranks[key] = r
        elif not key and r <= 60:
            leads.append(f'{r}. {n}, {p}, {school}')
    when = None
    if upd:
        mon = datetime.datetime.strptime(upd.group(1), '%b').month
        today = datetime.date.today()
        y = today.year if mon <= today.month else today.year - 1
        when = f'{y}-{mon:02d}-{int(upd.group(2)):02d}'
    return {'updated': when, 'ranks': ranks, 'rows': len(board)}, leads


def nflcom(P):
    t = fetch(NFLCOM)
    t = re.sub(r'<script.*?</script>|<style.*?</style>', '', t, flags=re.S)
    x = html.unescape(re.sub(r'<[^>]+>', '\n', t))
    i = x.find('Prospects who intend to enter')
    if i < 0:
        raise ValueError('NFL.com tracker: list heading not found')
    lines = [l.strip() for l in x[i:].split('\n') if l.strip()]
    names = []
    for l in lines[1:]:
        if l.startswith('Related Content'):
            break
        m = re.match(r'^(.+?),\s*([A-Za-z/]+)$', l)
        if m:
            names.append(m.group(1))
    if len(names) < 5:
        raise ValueError(f'NFL.com tracker parsed to {len(names)} names')
    ours = {norm(n): k for (k, n, *_r) in P}
    keys = sorted({ours[ALIAS.get(norm(n), norm(n))] for n in names if ALIAS.get(norm(n), norm(n)) in ours})
    return {'keys': keys, 'names': len(names)}


# cfbstats tables, by caption: column -> our stat key
CFB_MAP = {
    'Passing': {'Att': 'pa', 'Comp': 'pc', 'Yards': 'py', 'TD': 'ptd', 'Int': 'pint'},
    'Rushing': {'Att': 'ra', 'Yards': 'ry', 'TD': 'rtd'},
    'Receiving': {'Rec.': 'rec', 'Yards': 'rey', 'TD': 'retd'},
    'Tackles': {'Total': 'tk'},
    'Tackles For Loss': {'TFL': 'tfl'},
    'Sacks': {'Sacks': 'sk'},
    'Interceptions': {'Int.': 'int'},
    'Misc. Defense': {'Passes Broken Up': 'pbu', 'QB Hurries': 'qbh', 'Fumbles Forced': 'ff'},
}


def cfb_player(tid, pid):
    """(2026 season totals, 'through' date) from a cfbstats player page. Zero values are left out, as in draft_stats.txt."""
    t = fetch(CFB.format(tid=tid, pid=pid))
    thru = re.search(r'through (\d{1,2})/(\d{1,2})/(\d{4})', t)
    if not re.search(r'<li class="selected">2026</li>', t):
        raise ValueError('no 2026 season on the page')
    st, games = {}, 0
    for cap, body in re.findall(r'<caption>\s*([^<]+?)\s*</caption>(.*?)</table>', t, re.S):
        rows = [[re.sub(r'\s+', ' ', html.unescape(re.sub(r'<[^>]+>', '', c))).strip() for c in re.findall(r'<t[hd][^>]*>(.*?)</t[hd]>', tr, re.S)]
                for tr in re.findall(r'<tr[^>]*>(.*?)</tr>', body, re.S)]
        if len(rows) < 2 or rows[0][:1] != ['G']:
            continue
        head, vals = rows[0], rows[1]
        games = max(games, int(vals[0] or 0))
        for col, key in CFB_MAP.get(cap, {}).items():
            if col in head:
                v = float(vals[head.index(col)].replace(',', '') or 0)
                if v:
                    st[key] = int(v) if v == int(v) else v
    if games:
        st = {'g': games, **st}
    return st, (f'{thru.group(3)}-{int(thru.group(1)):02d}-{int(thru.group(2)):02d}' if thru else None)


def cfbstats(P, prev):
    players, thru, bad = dict(prev.get('players') or {}), [], []
    todo = [(k, tid, pid) for (k, *_m, tid, pid) in P if pid]
    for k, tid, pid in todo:
        try:
            st, th = cfb_player(tid, pid)
            if st.get('g'):
                players[k] = st
            if th:
                thru.append(th)
        except Exception as e:
            bad.append(f'{k}: {e}')
        time.sleep(1)
    if len(bad) > max(3, len(todo) // 10):
        raise ValueError(f'{len(bad)} of {len(todo)} cfbstats pages failed, e.g. {bad[:3]}')
    for b in bad:
        print(f'  cfbstats page failed, keeping the last values: {b}')
    return {'players': {k: v for k, v in players.items() if k in {t[0] for t in todo}}, 'thru': max(thru) if thru else prev.get('thru'), 'pages': len(todo) - len(bad)}


def main():
    P, SCHOOLS = load_rows()
    prev = json.loads(OUT.read_text()) if OUT.exists() else {}
    out = dict(prev)
    ok, failed = [], []
    only = [a for a in sys.argv[1:] if not a.startswith('--')]
    for name, fn in (('walter', lambda: walter(P, SCHOOLS)), ('declared', lambda: (nflcom(P), [])), ('stats', lambda: (cfbstats(P, prev.get('stats') or {}), []))):
        if only and name not in only:
            continue
        try:
            val, leads = fn()
            val['checked'] = datetime.date.today().isoformat()
            out[name] = val
            ok.append(name)
            print(f'{name}: ok', {k: v for k, v in val.items() if k not in ('ranks', 'keys', 'players')}, f"{len(val.get('ranks') or val.get('keys') or val.get('players') or [])} matched")
            for l in leads:
                print(f'  lead, not on our list: {l}')
        except Exception as e:
            failed.append(name)
            print(f'FAILED {name}: {e} (keeping the last good values)')
        time.sleep(2)
    if not DRY:
        OUT.write_text(json.dumps(out, indent=1, sort_keys=True) + '\n')
    print('draft_refresh:', 'ok', ok, 'failed', failed)
    return 1 if failed and not ok else 0


if __name__ == '__main__':
    sys.exit(main())
