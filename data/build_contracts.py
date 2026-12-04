"""Build data/nfl.json player contracts from PlainStats' own sources, and record where every row comes from.

Usage:  python3 -I data/build_contracts.py <folder with roster_<season>.csv and draft_picks.csv from nflverse>

Sources, in order of priority (each player row ends with a provenance code, a source index and the fields it verifies):
  r  REPORTED  data/ledger.csv: one row per deal, taken from a named news report or team announcement, with its URL.
               Fields the report states replace the old figures; fields it leaves blank are kept and listed as unverified.
               A player whose rookie deal (f) is replaced by a reported extension loses all the formula figures first,
               so rookie-scale guarantees and cap hits never sit next to the new deal.
  f  FORMULA   rookie contracts for the 2023-2026 draft classes, computed from the draft slot with the rookie scale in
               data/cba.json (anchored to real signings) and the CBA minimum salaries. Undrafted rookies get the minimum.
  m  MINIMUM   veterans on one-year league-minimum deals, valued with the CBA minimum salary table.
  p  PRACTICE  practice squad players, valued at the 2026 practice squad weekly pay times 18 weeks.
  u  UNVERIFIED  no sourced figure yet. The dollar fields are blanked in nfl.json and the page says the contract is being
               verified. The scheduled refresh replaces these with ledger rows over time.

Team rosters, draft slots, credited seasons and ages come from nflverse (data licensed CC BY 4.0).
The script never invents a contract: a player with no ledger row who is not covered by a formula keeps his row as 'u'.
"""
import csv, json, math, re, sys, unicodedata, datetime

NV = sys.argv[1].rstrip('/') + '/'
SEASON = 2026
D = json.load(open('data/nfl.json'))
CBA = json.load(open('data/cba.json'))
TEAMFIX = {'LA': 'LAR', 'JAC': 'JAX', 'LVR': 'LV', 'OAK': 'LV', 'SD': 'LAC', 'STL': 'LAR', 'WSH': 'WAS', 'ARZ': 'ARI',
           'KAN': 'KC', 'GNB': 'GB', 'NWE': 'NE', 'NOR': 'NO', 'TAM': 'TB', 'SFO': 'SF'}
tfix = lambda t: TEAMFIX.get(t, t)

def nn(n):
    n = unicodedata.normalize('NFKD', n).encode('ascii', 'ignore').decode().lower()
    n = re.sub(r'\b(jr|sr|ii|iii|iv|v)\b', '', n)
    return re.sub(r'[^a-z]', '', n)

# ---------- CBA helpers (data/rookie_scale.py) ----------
sys.path.insert(0, str(__import__('pathlib').Path(__file__).parent))
from rookie_scale import minsal, rookie_deal, PS, RS

# ---------- inputs ----------
ro = {}
TEAM_WEEK = {}   # newest roster week each team has (a team on its bye has no row for that week)
for r in csv.DictReader(open(NV + f'roster_{SEASON}.csv')):
    k = r['gsis_id']
    if k not in ro or int(r['week']) > int(ro[k]['week']): ro[k] = r
    TEAM_WEEK[r['team']] = max(TEAM_WEEK.get(r['team'], 0), int(r['week']))
ROST = [r for r in ro.values() if r['status'] in ('ACT', 'RES', 'DEV', 'INA', 'EXE')]
# any roster row this season, whatever the status (cut or waived players keep their stats): same name and team first
ANY = {}
for r in ro.values(): ANY.setdefault((nn(r['full_name']), tfix(r['team'])), r)
gid_any = lambda name, team: (ANY.get((nn(name), team)) or {}).get('gsis_id', '')

# Off the roster: his newest roster row says cut or retired, or he was on the active roster or practice squad and his team
# has posted a newer week without him. Such a player leaves his old team's list (the news feed keeps the release item).
# Reserve lists are left alone: nflverse does not repeat every reserve row each week. A ledger deal signed after that
# roster week keeps him (re-signed, roster file not caught up yet).
try:
    _wk_end = {}
    for _g in json.load(open('data/schedule.json'))['games']:
        _wk_end[_g[1]] = max(_wk_end.get(_g[1], ''), _g[2])
except (OSError, ValueError, KeyError):
    _wk_end = {}
# The roster file keeps one row per player, so once he signs elsewhere his old team's row is gone and the check above finds
# nothing (Daniel Jones, waived by IND, then on ATL's practice squad, Dec 2, 2026). Two more ways off: his newest row is on
# another team's practice squad (a new contract; a trade never lands there), or a news item in data/moves.json says this
# team released or waived him (the words after the verb name him) after his ledger deal was signed.
GID_ROW = {r['gsis_id']: r for r in ro.values()}
ANY_NAME = {}
for r in ro.values(): ANY_NAME.setdefault(nn(r['full_name']), []).append(r)
NICK = {t['name']: t['id'] for t in D.get('teams', [])}
_REL = re.compile(r"\b(?:release[sd]?|waive[sd]?|cut[s]?|part(?:s|ed)? ways with)\s+(.*?)(?=,|;| and [a-z]| and \S+ (?:release|waive|cut|part)| as | after | at | to | following |$)")
_PART = re.compile(r"\b(\w+) and (?:[A-Z]{1,4} )?(.+?) (?:agree|agreed|agrees) to part ways")
def _nick_team(head, start):
    """The team whose nickname comes right before the verb ("Eagles waive ..."), else the one that leads the headline."""
    w = head[:start].split()
    if w and w[-1] in NICK: return NICK[w[-1]]
    return NICK.get((head.split() or [''])[0])
RELEASED_BY = {}  # (nn(name), team) -> newest iso date a news item says that team let him go
try:
    for _m in json.load(open('data/moves.json')).get('moves', []):
        _h = _m.get('head') or ''
        _hits = [(x.group(1), _nick_team(_h, x.start())) for x in _REL.finditer(_h)]
        _hits += [(x.group(2), NICK.get(x.group(1))) for x in _PART.finditer(_h)]
        for _nm in _m.get('players') or []:
            for _clause, _t in _hits:
                if _t and nn(_nm) and nn(_nm) in nn(_clause):  # nn() drops dots, spaces and Jr.: "AJ Dillon" = "A.J. Dillon"
                    _k = (nn(_nm), _t)
                    RELEASED_BY[_k] = max(RELEASED_BY.get(_k, ''), _m.get('iso') or '')
except (OSError, ValueError):
    pass
def newest_row(name, gid=None):
    if gid and gid in GID_ROW: return GID_ROW[gid]
    c = ANY_NAME.get(nn(name), [])
    return c[0] if len(c) == 1 else None
def off_roster(name, team, lg=None, gid=None):
    r = ANY.get((nn(name), team))
    if not r:
        n = newest_row(name, gid)
        if n and tfix(n['team']) != team and n['status'] == 'DEV': return f"on the {tfix(n['team'])} practice squad, week {n['week']}"
        rel = RELEASED_BY.get((nn(name), team))
        if rel and rel > ((lg or {}).get('signed') or ''): return f'released {rel}'
        return None
    wk = int(r['week'])
    if r['status'] in ('CUT', 'RET'): why = 'cut' if r['status'] == 'CUT' else 'retired'
    elif r['status'] in ('ACT', 'INA', 'DEV') and wk < TEAM_WEEK.get(r['team'], 0): why = 'not on the roster since'
    else: return None
    if lg and (lg.get('signed') or '') > _wk_end.get(wk, '9999'): return None
    return f'{why} week {wk}'
OFF = []
# Rows taken off are parked in data/off_roster.json (build input) and come back, as they were, if the roster lists the
# player on that team again (cut on Tuesday, back on the practice squad on Wednesday).
try: PARKED = json.load(open('data/off_roster.json'))['rows']
except (OSError, ValueError, KeyError): PARKED = []
byKey = {}
for r in ROST: byKey.setdefault((nn(r['full_name']), tfix(r['team'])), r)
byName = {}
for r in ROST: byName.setdefault(nn(r['full_name']), []).append(r)

# Names differ between sources (Matt/Matthew, Greg/Gregory, Mike/Michael): fall back to last name + first initial on the same team.
byLast = {}
for r in ROST: byLast.setdefault((nn(r['last_name']), tfix(r['team'])), []).append(r)
def roster_row(name, team):
    r = byKey.get((nn(name), team))
    if r: return r
    c = byName.get(nn(name), [])
    if len(c) == 1: return c[0]
    if (nn(name), team) in ANY: return None   # he is on this team's list under exactly this name (cut, waived): never borrow a teammate's row
    parts = name.split()
    if len(parts) >= 2:
        last = nn(' '.join(p for p in parts[1:] if nn(p) not in ('jr', 'sr', 'ii', 'iii', 'iv', 'v')) or parts[-1])
        first = nn(parts[0])[:1]
        c = [x for x in byLast.get((last, team), []) if nn(x['first_name'])[:1] == first]
        if len(c) == 1: return c[0]
    return None

# Players on no 2026 roster row (injured reserve, retired, off the list) still need an id for their stats: use nflverse players.csv.
PLY = {}
try:
    for r in csv.DictReader(open(NV + 'players.csv')):
        if r['gsis_id'] and (r['last_season'] or '0') >= str(SEASON - 2):
            PLY.setdefault(nn(r['display_name']), []).append(r['gsis_id'])
            PLY.setdefault(('l', nn(r['last_name']), nn(r['display_name'].split()[0])[:1]), []).append(r['gsis_id'])
except FileNotFoundError: pass
def gid_alt(name):
    c = PLY.get(nn(name), [])
    if len(c) == 1: return c[0]
    w = [x for x in name.split() if nn(x) not in ('jr', 'sr', 'ii', 'iii', 'iv', 'v')]
    if len(w) >= 2:
        c = PLY.get(('l', nn(' '.join(w[1:])), nn(w[0])[:1]), [])
        if len(c) == 1: return c[0]
    return ''

picks, probowl, dteam, pfr = {}, {}, {}, {}
for r in csv.DictReader(open(NV + 'draft_picks.csv')):
    if r['gsis_id']:
        picks[r['gsis_id']] = (int(r['season']), int(r['pick']), int(r['round']))
        probowl[r['gsis_id']] = int(r['probowls'] or 0); dteam[r['gsis_id']] = tfix(r['team']); pfr[r['gsis_id']] = r['pfr_player_id']

# Proven performance escalator (CBA Article 7): fourth-year raise for round 2-7 picks who played a lot.
# Snap shares per season from nflverse snap counts (share of his team's offensive or defensive snaps over the season).
SNAP = {}
def load_snaps(y):
    try: rows = list(csv.DictReader(open(NV + f'snap_counts_{y}.csv')))
    except FileNotFoundError: return
    team_off, team_def, pl = {}, {}, {}
    for r in rows:
        if r['game_type'] != 'REG': continue
        g = (r['team'], r['game_id'])
        o, d = float(r['offense_snaps'] or 0), float(r['defense_snaps'] or 0)
        op, dp = float(r['offense_pct'] or 0), float(r['defense_pct'] or 0)
        if op > 0: team_off[g] = max(team_off.get(g, 0), o / op)
        if dp > 0: team_def[g] = max(team_def.get(g, 0), d / dp)
        a = pl.setdefault((r['pfr_player_id'], r['team']), [0, 0]); a[0] += o; a[1] += d
    tot_o, tot_d = {}, {}
    for (t, _), v in team_off.items(): tot_o[t] = tot_o.get(t, 0) + v
    for (t, _), v in team_def.items(): tot_d[t] = tot_d.get(t, 0) + v
    for (pid, t), (o, d) in pl.items():
        sh = max(o / tot_o[t] if tot_o.get(t) else 0, d / tot_d[t] if tot_d.get(t) else 0)
        SNAP[(pid, y)] = max(SNAP.get((pid, y), 0), sh)
for y in (SEASON - 3, SEASON - 2, SEASON - 1): load_snaps(y)
TEND = CBA['rfaTenders']['2026']
def ppe_salary(gid, cls, rnd):
    if cls != SEASON - 3 or rnd < 2 or not SNAP: return 0
    sh = [SNAP.get((pfr.get(gid), cls + k), 0) for k in range(3)]
    if probowl.get(gid, 0) >= 1: return TEND['second']
    if all(x >= 0.55 for x in sh): return TEND['original'] + 250000
    need = 0.60 if rnd == 2 else 0.35
    if sum(sh) / 3 >= need or sum(x >= need for x in sh) >= 2: return TEND['original']
    return 0

ledger = list(csv.DictReader(open('data/ledger.csv')))
L = {(nn(x['name']), x['team']): x for x in ledger}

# Waiver claims: the claiming team takes over the contract as it stands (CBA), so a claimed player's row and ledger deal
# move to the new team ("Chargers claim RB Jaleel McLaughlin off waivers from the Browns", data/moves.json). He moves once
# the roster no longer lists him on the old team (the claim is official before nflverse catches up the next day), and
# never when a ledger deal for him was signed after the claim (that is a new contract, not the claimed one).
_CLAIM = re.compile(r"\bclaims?\s+(?:[A-Z]{1,4}\s+)?(.+?)(?=\s+(?:off waivers|from)\b)(?:.*?\bfrom (?:the )?(\w+))?")
CLAIMS = {}  # nn(name) -> (iso, claiming team, team he came from or None), newest claim wins
try:
    for _m in sorted(json.load(open('data/moves.json')).get('moves', []), key=lambda m: m.get('iso') or ''):
        _h = _m.get('head') or ''
        for x in _CLAIM.finditer(_h):
            _to, _from = _nick_team(_h, x.start()), NICK.get(x.group(2) or '')
            for _nm in _m.get('players') or []:
                if _to and nn(_nm) and nn(_nm) in nn(x.group(1)):
                    CLAIMS[nn(_nm)] = (_m.get('iso') or '', _to, _from)
except (OSError, ValueError):
    pass
def claimed_to(name, team, lg=None):
    """The team that claimed him off waivers from `team`, when his row should move there now, else None."""
    c = CLAIMS.get(nn(name))
    if not c or c[1] == team or (c[2] and c[2] != team) or (nn(name), team) in byKey: return None
    if ((lg or {}).get('signed') or '') > c[0]: return None
    return c[1]
CLAIMED = []
for (k, team), lg in list(L.items()):
    to = claimed_to(lg['name'], team, lg)
    if to and (k, to) not in L:
        L[(k, to)] = dict(lg, team=to); del L[(k, team)]

opt = CBA['fifthYearOptions2023']
OPT_EX = {nn(k): v for k, v in opt['exercised'].items()}
EXTENDED = {nn(k) for k in opt['extended']}

def age_of(r):
    try:
        b = datetime.date.fromisoformat(r['birth_date'])
        return SEASON - b.year - (1 if (9, 1) < (b.month, b.day) else 0)
    except Exception: return None

def pos_of(r):
    p, dp = r['position'], r['depth_chart_position']
    if p == 'OL': return {'T': 'LT', 'G': 'LG', 'C': 'C'}.get(dp, 'LG')
    if p == 'DL': return 'EDGE' if dp == 'DE' else 'IDL'
    if p == 'LB':
        try: w = int(r['weight'])
        except Exception: w = 240
        return 'EDGE' if dp == 'OLB' and w >= 245 else 'LB'
    if p == 'DB': return 'CB' if dp in ('CB', 'DB') else 'S'
    if p == 'RB' and dp == 'FB': return 'FB'
    return p

SRC = []
YC = {}
def src_id(name, url):
    for i, s in enumerate(SRC):
        if s[1] == url: return i
    SRC.append([name, url]); return len(SRC) - 1
CBA_SRC = src_id('PlainStats rookie scale and CBA minimum salaries (data/cba.json)', 'data/cba.json')

# row layout: name, team, pos, age, total, apy, gtd, fullyGtd, endYear, voidFlag, capHit2026, base, bonus, deadPre, deadPost,
#             prov, srcIndex, verifiedFields, reportedSigningBonus
def blank(name, team, pos, age):
    return [name, team, pos, age, None, None, None, None, None, 0, None, None, None, None, None]

def apply_rookie(row, deal, cls, pick, name, gid=None, team=None, rnd=None):
    k = SEASON - cls  # contract year index this season
    if gid:
        esc = ppe_salary(gid, cls, rnd or 9)
        if esc > deal['base'][SEASON]:
            deal['cap'][SEASON] += esc - deal['base'][SEASON]; deal['total'] += esc - deal['base'][SEASON]; deal['base'][SEASON] = esc
        if team and dteam.get(gid) and dteam[gid] != team:
            # traded or re-signed elsewhere: the signing bonus stays with his first team, so only salary counts here
            deal['cap'][SEASON] = deal['base'][SEASON]; deal['traded'] = True
    end = deal['end']
    ex = OPT_EX.get(nn(name), False) if cls == 2023 and deal['r1'] else False
    if ex is not False: end = cls + 4
    rem_bonus = round(deal['bonus'] * (4 - k) / 4)
    gtd_full = deal['r1']  # first-round deals are fully guaranteed in practice
    gtd = deal['total'] if gtd_full else deal['bonus']
    rem_base = sum(v for y, v in deal['base'].items() if y >= SEASON)
    pr = 0 if deal.get('traded') else round(deal['bonus'] / 4)
    sched = {}
    for y in range(SEASON, deal['end'] + 1):
        b = deal['base'][y]; o = pr if y == SEASON or not deal.get('traded') else 0
        o = pr if not deal.get('traded') else 0
        sched[str(y)] = [b, o, b + o]
    if ex: sched[str(cls + 4)] = [ex, 0, ex]
    YC[row[0] + '|' + (team or row[1])] = sched
    rem_bonus = 0 if deal.get('traded') else rem_bonus
    row[4:15] = [deal['total'], round(deal['total'] / 4), gtd, gtd, end, 0, deal['cap'][SEASON], deal['base'][SEASON],
                 pr, rem_bonus + (rem_base if gtd_full else 0), pr + (deal['base'][SEASON] if gtd_full else 0)]

def udfa_row(row, cs):
    # Undrafted players sign for the league minimum, but the length, signing bonus and guarantees are not in any table, and a
    # signing bonus changes the cap hit. So only this season's minimum base salary is filled (ver 's'); the rest stays blank and
    # the pages say it is being verified.
    row[4:15] = [None, None, None, None, None, 0, None, minsal(cs, SEASON), None, None, None]

def minimum_row(row, cs):
    vsb = CBA['vetSalaryBenefit']
    cap = minsal(vsb['countsAsCredited'], SEASON) if cs >= vsb['minCredited'] else minsal(cs, SEASON)
    sal = minsal(cs, SEASON)
    row[4:15] = [sal, sal, 0, 0, SEASON, 0, cap, sal, 0, 0, 0]

count = {'r': 0, 'f': 0, 'm': 0, 'p': 0, 'u': 0}
out = []
seen = set()
_have = {(nn(p[0]), p[1]) for p in D['players']}
_still, BACK = [], []
for p in PARKED:
    _to = claimed_to(p[0], p[1])
    if _to and (nn(p[0]), _to) not in _have:  # parked when his old team waived him, then claimed: back, on the new team
        p = [p[0], _to] + list(p[2:]); CLAIMED.append(f'{p[0]} ({_to})')
    k = (nn(p[0]), p[1])
    if k in _have: continue                                  # re-added by hand or by the ledger since
    if byKey.get(k) and not off_roster(p[0], p[1], L.get(k), p[19] if len(p) > 19 else None):
        D['players'].append(p); _have.add(k); BACK.append(f'{p[0]} ({p[1]})')
    else: _still.append(p)
PARKED = _still
_parked_keys = {(nn(p[0]), p[1]) for p in PARKED}
OLD_SRC = D.get('sources') or []
def park(p):
    """A row as it goes into off_roster.json: its source index points into this build's old list, which is renumbered on
    every build, so the source name and URL travel with it (index 20)."""
    p = list(p)
    _parked_keys.add((nn(p[0]), p[1]))
    if len(p) > 16 and len(p) < 21 and isinstance(p[16], int) and 0 <= p[16] < len(OLD_SRC):
        p += [None] * (20 - len(p)) + [list(OLD_SRC[p[16]][:2])]
    return p
for p in D['players']:
    row = list(p[:15]) + [None] * (15 - len(p[:15]))
    _to = claimed_to(row[0], row[1])
    if _to and (nn(row[0]), _to) not in _have:
        CLAIMED.append(f'{row[0]} ({row[1]} to {_to})'); row[1] = _to; _have.add((nn(row[0]), _to)); p = [p[0], _to] + list(p[2:])
    name, team = row[0], row[1]
    key = (nn(name), team)
    _off = off_roster(name, team, L.get(key), p[19] if len(p) > 19 else None)
    if _off:
        OFF.append(f'{name} ({team}, {_off})'); PARKED.append(park(p))
        n = newest_row(name, p[19] if len(p) > 19 else None)
        if (_off.startswith('on the ') and n and (nn(n['full_name']), tfix(n['team'])) not in _have
                and not off_roster(n['full_name'], tfix(n['team']), None, n['gsis_id'])):
            # signed to another team's practice squad: list him there, on practice squad pay (his old deal is parked)
            D['players'].append(blank(n['full_name'], tfix(n['team']), row[2], row[3])); _have.add((nn(n['full_name']), tfix(n['team'])))
        continue
    r = roster_row(name, team)
    if r: seen.add(r['gsis_id'])
    prov, sid, ver, sb = 'u', -1, '', None
    lg = L.get(key)
    if lg:
        prov, sid = 'r', src_id(lg['source'], lg['url'])
        if len(p) > 15 and p[15] == 'f':  # a rookie deal replaced by a reported new deal: the formula figures no longer apply
            row[4:15] = [None] * 5 + [0] + [None] * 5
        F =[('total', 4, 't'), ('apy', 5, 'a'), ('gtd', 6, 'g'), ('fully_gtd', 7, 'f'), ('end', 8, 'e'), ('cap2026', 10, 'c'), ('bonus', 12, 'b')]
        for col, i, ch in F:
            v = (lg.get(col) or '').strip()
            if v:
                v = int(float(v))
                if col == 'bonus': sb = v; ver += ch; continue  # total signing bonus is shown as reported, not as this year's share
                row[i] = v; ver += ch
        if lg['pos']: row[2] = row[2] or lg['pos']
    elif r and r['status'] != 'DEV' and r['gsis_id'] in picks and picks[r['gsis_id']][0] >= SEASON - 3:
        # a drafted player cut and signed to a practice squad is on practice squad pay, not his rookie deal
        cls, pk, rnd = picks[r['gsis_id']]
        deal = rookie_deal(pk, cls)
        # a player whose old row pays far more than the scale has likely been extended: leave him for the ledger
        if nn(name) not in EXTENDED:
            if not (row[5] and row[5] > 2.2 * deal['total'] / 4 and row[5] > 5e6):
                apply_rookie(row, deal, cls, pk, name, r['gsis_id'], team, rnd)
                prov, sid, ver = 'f', CBA_SRC, 'tagfecb'
    elif r and r['status'] == 'DEV':
        exp = int(r['years_exp'] or 0)
        wk = PS['weeklyVet'] if exp > 2 else PS['weekly']
        cap = wk * PS['weeks']
        row[4:15] = [cap, cap, 0, 0, SEASON, 0, cap, cap, 0, 0, 0]
        prov, sid, ver = 'p', src_id(CBA['practiceSquad']['src'][0], CBA['practiceSquad']['src'][1]), 'tagfecb'
    elif r and not r['draft_number'] and int(r['rookie_year'] or 0) >= SEASON - 1:
        udfa_row(row, int(r['years_exp'] or 0)); prov, sid, ver = 'm', src_id(CBA['minSalary']['src'][0], CBA['minSalary']['src'][1]), 's'
    elif r and row[10] and row[4] and row[4] <= 1.6e6:
        exp = int(r['years_exp'] or 0)
        vsb = CBA['vetSalaryBenefit']
        expect = minsal(vsb['countsAsCredited'], SEASON) if exp >= vsb['minCredited'] else minsal(exp, SEASON)
        if abs(row[10] - expect) <= 0.25 * expect:
            minimum_row(row, exp); prov, sid, ver = 'm', src_id(CBA['minSalary']['src'][0], CBA['minSalary']['src'][1]), 'tagfecb'
    ar = r or ANY.get(key)
    if ar:
        a = age_of(ar)
        if a: row[3] = a
    count[prov] += 1
    out.append(row + [prov, sid, ver, sb, r['gsis_id'] if r else (gid_any(name, team) or gid_alt(name))])

# ledger deals for players not yet in the table (new signings): add them from the report
have = {(nn(r[0]), r[1]) for r in out}
for (k, team), lg in L.items():
    if (k, team) in have: continue
    _off = off_roster(lg['name'], team, lg)
    if _off and (k, team) in _parked_keys: continue   # already parked, contract and all
    r = byKey.get((k, team))
    row = blank(lg['name'], team, lg['pos'] or (pos_of(r) if r else ''), age_of(r) if r else None)
    ver, sb = '', None
    for col, i, ch in [('total', 4, 't'), ('apy', 5, 'a'), ('gtd', 6, 'g'), ('fully_gtd', 7, 'f'), ('end', 8, 'e'), ('cap2026', 10, 'c'), ('bonus', 12, 'b')]:
        v = (lg.get(col) or '').strip()
        if not v: continue
        v = int(float(v))
        if col == 'bonus': sb = v; ver += ch; continue
        row[i] = v; ver += ch
    if row[5] is None and row[4] and lg.get('years'): row[5] = round(row[4] / int(lg['years']))
    if row[8] is None and lg.get('years') and lg.get('signed'): row[8] = int(lg['signed'][:4]) + int(lg['years']) - (0 if lg['signed'][5:7] > '02' else 1)
    if row[10] is None and row[4] and lg.get('years'):  # estimate this year's cap hit from the terms
        yrs = int(lg['years']); row[10] = round((sb or 0) / min(yrs, 5) + (row[4] - (sb or 0)) / yrs * 0.6)
        row[12] = round((sb or 0) / min(yrs, 5)); row[11] = row[10] - row[12]
    if _off:  # a deal for a player the roster no longer lists on that team (released): park it so his release page keeps it
        g = (newest_row(lg['name']) or {}).get('gsis_id') or gid_any(lg['name'], team) or gid_alt(lg['name'])
        OFF.append(f"{lg['name']} ({team}, {_off})"); PARKED.append(row + ['r', -1, ver, sb, g, [lg['source'], lg['url']]]); continue
    if seen is not None and r: seen.add(r['gsis_id'])
    out.append(row + ['r', src_id(lg['source'], lg['url']), ver, sb, r['gsis_id'] if r else '']); count['r'] += 1

# rostered draft picks and undrafted rookies missing from the old list
added = 0
for r in ROST:
    if r['gsis_id'] in seen or r['status'] == 'DEV': continue
    t = tfix(r['team'])
    row = blank(r['full_name'], t, pos_of(r), age_of(r))
    if r['gsis_id'] in picks and picks[r['gsis_id']][0] >= SEASON - 3:
        cls, pk, rnd = picks[r['gsis_id']]
        apply_rookie(row, rookie_deal(pk, cls), cls, pk, r['full_name'], r['gsis_id'], t, rnd)
    elif not r['draft_number'] and int(r['rookie_year'] or 0) >= SEASON - 1:
        udfa_row(row, int(r['years_exp'] or 0))
        out.append(row + ['m', src_id(CBA['minSalary']['src'][0], CBA['minSalary']['src'][1]), 's', None, r['gsis_id']]); count['m'] += 1; added += 1
        continue
    else: continue
    out.append(row + ['f', CBA_SRC, 'tagfecb', None, r['gsis_id']]); count['f'] += 1; added += 1

# One row per player: the old list and the roster can spell a name differently (Andres / Andy Borregales), which
# added the same player twice. Keep the better-sourced row (r > m > p > f > u), then the roster's spelling.
RANK = {'r': 0, 'm': 1, 'p': 2, 'f': 3, 'u': 4}
ROSTER_NAME = {r['gsis_id']: r['full_name'] for r in ro.values()}
best, dups = {}, 0
for i, row in enumerate(out):
    g = row[19]
    if not g: continue
    j = best.get(g)
    if j is None: best[g] = i; continue
    a, c = out[j], row
    keep = min((a, c), key=lambda x: (RANK.get(x[15], 9), x[0] != ROSTER_NAME.get(g, x[0])))
    best[g] = j if keep is a else i; dups += 1
drop = {i for i, row in enumerate(out) if row[19] and best[row[19]] != i}
out = [row for i, row in enumerate(out) if i not in drop]
count = {k: sum(1 for x in out if x[15] == k) for k in count}

# Unverified rows keep only name, team, position and age: PlainStats does not publish a dollar figure it cannot source.
HIDE = [4, 5, 6, 7, 8, 10, 11, 12, 13, 14]
for row in out:
    if row[15] == 'u':
        for i in HIDE: row[i] = None
        row[9] = 0
D['players'] = out
D['sources'] = SRC
D['asOf'] = datetime.date.today().isoformat()  # the pages and the sitemap date themselves from this, so it moves with every rebuild
D['prov'] = {'asOf': datetime.date.today().isoformat(), 'counts': count, 'added': added,
             'legend': {'r': 'Reported in a named news report or team announcement', 'f': 'Calculated with the rookie scale and CBA minimum salaries',
                        'm': 'League-minimum deal, valued with the CBA minimum salary table (undrafted players: this season\'s minimum base salary only)', 'p': 'Practice squad pay set by the CBA',
                        'u': 'No sourced figure yet; the page shows "contract being verified"'}}
json.dump(D, open('data/nfl.json', 'w'), separators=(',', ':'))
json.dump({'asOf': D['prov']['asOf'], 'note': 'Year-by-year cap hits PlainStats calculates itself: rookie contracts from the rookie scale and CBA minimums (data/cba.json), plus exercised fifth-year options. Each row: [base salary, bonus counted, cap hit].', 'contracts': YC},
          open('data/years_calc.json', 'w'), separators=(',', ':'))
json.dump({'note': 'Rows build_contracts.py took off because the nflverse roster no longer lists the player on that team. Build input; never shown.', 'rows': PARKED},
          open('data/off_roster.json', 'w'), ensure_ascii=False, separators=(',', ':'))
if CLAIMED: print('claimed off waivers, moved with his contract:', len(CLAIMED), '-', '; '.join(CLAIMED))
if BACK: print('back on the roster, restored:', len(BACK), '-', '; '.join(BACK))
if OFF: print('off the roster, removed:', len(OFF), '-', '; '.join(OFF))
print('rows', len(out), 'duplicates merged', dups, 'with gsis id', sum(1 for x in out if x[19]), count, 'added', added, 'sources', len(SRC))
