"""Builds data/draft.json for the Plain Cap Draft page (#draft).

Inputs, all edited by hand or by the daily refresh task:
  P        one row per prospect (below). w = WalterFootball big-board rank, b = NFL Draft Buzz
           big-board rank, a = NFL Draft Buzz "AVG RANK" across outlets. Use None when he is not on
           that board. tid/pid are his cfbstats.com team and player ids (player page
           https://cfbstats.com/2026/player/<tid>/<pid>/index.html); pid is None for offensive
           linemen and anyone cfbstats lists without a player page.
  data/draft_stats.txt
           one line per prospect: "<key> {json}" with his 2026 season totals from his cfbstats page
           (g games, pc/pa/py/ptd/pint passing, ra/ry/rtd rushing, rec/rey/retd receiving,
           tk tackles, tfl, sk sacks, int, pbu, qbh QB hurries, ff forced fumbles). Omit zero values.
  data/draft_espn.txt
           one line per prospect: "<key> <ESPN athlete id>" for his headshot
           (https://a.espncdn.com/i/headshots/college-football/players/full/<id>.png). Find the id with
           https://site.web.api.espn.com/apis/common/v3/search?query=<First%20Last>&limit=10&mode=prefix&type=player
           and take the NCAA Football result on his school. SCHOOLS rows end with the school's ESPN team id
           (logo https://a.espncdn.com/i/teamlogos/ncaa/500/<id>.png; same search with type=team).
  ASOF, STATS_THRU, BOARD_DATES
           dates (YYYY-MM-DD): today, the "through" date printed on cfbstats pages, and the
           update date of each board.

  RETURNING
           players who announced they will play college football in 2027 instead of entering this draft,
           with the date and a named report. They are taken off the board even while a board still ranks
           them (boards lag), and the page lists them under "Staying in school". Rumors, "expected to
           return" and "leaning" do not count: only the player's own announcement or a named report of it.
  DECLARED
           players on the NFL.com 2027 underclassmen tracker (they have said they will enter the draft).
           https://www.nfl.com/news/2027-nfl-draft-underclassmen-tracker-which-college-football-players-intend-to-enter
           Seniors out of eligibility need no declaration, so a missing tag means nothing for them.

Rules: never invent a rank or a stat. A prospect stays on the list while at least one board ranks
him, unless RETURNING has him. School codes must be keys of SCHOOLS (add the school with its colors if a new one appears).
Group (grp) is one of QB RB WR TE OT IOL EDGE DT LB CB S. Run: python3 -I data/build_draft.py
The page computes the consensus order, grades, roles, traits, the mock and rookie pay itself.
Boards: WalterFootball 2027 big board and NFL Draft Buzz big board. College stats: cfbstats.com.
Rookie scale: PlainStats' own scale from real 2026 signings (data/rookie_scale.py, data/cba.json)."""
import json, re, sys, pathlib

HERE = pathlib.Path(__file__).parent
OUT = pathlib.Path(sys.argv[1]) if len(sys.argv) > 1 else HERE / 'draft.json'
ASOF = '2026-12-17'
STATS_THRU = '2026-12-12'
BOARD_DATES = {'w': '2026-12-16', 'b': '2026-12-15'}

# key: (name, group, school code, class, height, weight, walter rank, buzz rank, buzz avg, cfbstats team id, cfbstats player id)
P = [
 ('jsmith', 'Jeremiah Smith', 'WR', 'OSU', 'JR', '6-4', 222, 1, 1, 1.1, 518, 50312218),
 ('lmoore', 'Leonard Moore', 'CB', 'ND', 'JR', '6-2', 197, 2, 4, 3.3, 513, 50309847),
 ('simmons', 'Colin Simmons', 'EDGE', 'TEX', 'JR', '6-3', 246, 3, 2, 4.5, 703, 50312306),
 ('gilliam', 'Xavier Gilliam', 'DT', 'TENN', 'JR', '6-2', 305, 4, None, None, 694, 50303952),
 ('becker', 'Charlie Becker', 'WR', 'IND', 'JR', '6-4', 208, 5, 17, 10.9, 306, 50304327),
 ('erobinson', 'Ellis Robinson IV', 'CB', 'UGA', 'JR', '6-0', 180, 6, 9, 18.7, 257, 50310449),
 ('stewart', 'Dylan Stewart', 'EDGE', 'SC', 'JR', '6-5', 250, 7, 3, 4.8, 648, 50310495),
 ('seaton', 'Jordan Seaton', 'OT', 'LSU', 'JR', '6-5', 311, 8, 13, 12.3, 365, None),
 ('mensah', 'Darian Mensah', 'QB', 'MIA', 'JR', '6-3', 205, 10, 26, 23.0, 415, 2000040),
 ('carr', 'CJ Carr', 'QB', 'ND', 'JR', '6-2', 215, 9, 7, 18.9, 513, 50310480),
 ('tgreen', "Trey'Dez Green", 'TE', 'LSU', 'JR', '6-7', 242, 11, 19, 22.3, 365, 50312143),
 ('baugh', 'Jadan Baugh', 'RB', 'UF', 'JR', '6-1', 225, 12, 29, 19.6, 235, 50309802),
 ('duff', 'KJ Duff', 'WR', 'RUT', 'JR', '6-6', 225, 13, 28, 41.1, 587, 50312274),
 ('goosby', 'Trevor Goosby', 'OT', 'TEX', 'SR', '6-7', 325, 15, 20, 25.9, 703, None),
 ('kjones', 'Kelley Jones', 'CB', 'MSST', 'SR', '6-4', 205, 14, 25, 32.5, 430, 2000009),
 ('tjohnson', 'Tae Johnson', 'S', 'ND', 'JR', '6-2', 200, 16, 31, 33.0, 513, 50310479),
 ('chambliss', 'Trinidad Chambliss', 'QB', 'MISS', 'SR', '6-0', 210, 31, 30, 25.9, 433, 1136057),
 ('manning', 'Arch Manning', 'QB', 'TEX', 'SR', '6-4', 222, None, 15, 24.2, 703, 2001506),
 ('oyebadejo', 'Emmanuel Oyebadejo', 'DT', 'UF', 'SR', '6-6', 299, 18, None, None, 235, 1246555),
 ('pierre', 'Yhonzae Pierre', 'EDGE', 'BAMA', 'SR', '6-4', 251, 22, 21, 26.9, 8, 2000235),
 ('ccoleman', 'Cam Coleman', 'WR', 'TEX', 'JR', '6-3', 204, 48, 6, 22.8, 703, 50310429),
 ('rcw', 'Ryan Coleman-Williams', 'WR', 'BAMA', 'JR', '6-0', 184, 30, None, None, 8, 50312040),
 ('bolden', 'KJ Bolden', 'S', 'UGA', 'JR', '6-0', 195, 23, 11, 27.7, 257, 50311183),
 ('hampton', 'Ashton Hampton', 'CB', 'CLEM', 'JR', '6-2', 205, 24, 27, 17.4, 147, 50312065),
 ('acollins', 'Audavion Collins', 'CB', 'PSU', 'SR', '5-11', 183, 32, None, None, 539, 1177633),
 ('berry', 'Zeke Berry', 'CB', 'MICH', 'SR', '5-11', 188, 44, None, None, 418, 1180019),
 ('zwilliams', 'Zereoue Williams', 'OT', 'UTAH', 'SR', '6-8', 305, 33, 49, 23.6, 732, None),
 ('dmoore', 'Dante Moore', 'QB', 'ORE', 'SR', '6-3', 220, 27, 18, 19.9, 529, 2000295),
 ('marsh', 'Nick Marsh', 'WR', 'IND', 'JR', '6-3', 210, 26, 38, 28.5, 306, 50312177),
 ('gjohnson', 'Greg Johnson', 'IOL', 'MINN', 'SR', '6-6', 325, 19, 41, 24.8, 428, None),
 ('rharris', 'Reed Harris', 'WR', 'ASU', 'SR', '6-5', 220, 17, None, None, 28, 2000413),
 ('heldt', 'Will Heldt', 'EDGE', 'CLEM', 'SR', '6-6', 260, 34, 45, 40.2, 147, 2000036),
 ('mestemaker', 'Drew Mestemaker', 'QB', 'OKST', 'SO', '6-3', 215, 28, 5, 13.1, 521, 50259623),
 ('benefield', 'Ty Benefield', 'S', 'LSU', 'SR', '6-3', 216, 20, None, None, 365, 2000753),
 ('jharris', 'Jackson Harris', 'WR', 'LSU', 'JR', '6-2', 205, 25, 39, 36.7, 365, 2000690),
 ('jamjohnson', 'Jamari Johnson', 'TE', 'ORE', 'SR', '6-5', 255, 35, 37, 28.0, 529, 2002973),
 ('viliamu', 'Kyngstonn Viliamu-Asa', 'LB', 'ND', 'JR', '6-3', 234, 36, 16, 38.9, 513, 50311235),
 ('traore', 'Boubacar Traore', 'EDGE', 'ND', 'SR', '6-5', 253, 37, 50, 30.9, 513, 2001485),
 ('echoles', 'Will Echoles', 'DT', 'MISS', 'JR', '6-3', 315, 38, 8, 14.4, 433, 50311247),
 ('reynolds', 'Luke Reynolds', 'TE', 'VT', 'JR', '6-4', 250, 39, None, None, 742, 50310486),
 ('moten', 'Ahmad Moten Sr.', 'DT', 'MIA', 'SR', '6-3', 300, 40, None, None, 415, 1179981),
 ('lacy', 'Kewan Lacy', 'RB', 'MISS', 'JR', '5-11', 205, 41, None, None, 433, 50312188),
 ('mcdonald', 'Jelani McDonald', 'S', 'TEX', 'SR', '6-2', 201, 42, None, None, 703, 2002969),
 ('dwilson', 'Damon Wilson II', 'EDGE', 'MIA', 'SR', '6-4', 250, 64, 47, 81.4, 415, 2002195),
 ('swain', 'Vicari Swain', 'CB', 'SC', 'SR', '6-0', 193, 43, None, None, 648, 2001556),
 ('csmith', 'Carter Smith', 'OT', 'IND', 'SR', '6-5', 310, 45, 22, 51.6, 306, None),
 ('talich', 'Luke Talich', 'S', 'ND', 'SR', '6-4', 222, 46, None, None, 513, 1205332),
 ('washington', "A'Mauri Washington", 'DT', 'ORE', 'SR', '6-3', 325, 47, 32, 36.1, 529, 2000799),
 ('sellers', 'LaNorris Sellers', 'QB', 'SC', 'SR', '6-3', 238, 49, None, None, 648, 2002443),
 ('kjackson', 'Kenyatta Jackson Jr.', 'EDGE', 'OSU', 'SR', '6-6', 263, 50, None, None, 518, 1177851),
 ('drobinson', 'Duce Robinson', 'WR', 'FSU', 'SR', '6-6', 230, 60, None, None, 234, 1208932),
 ('lauck', 'Trevor Lauck', 'OT', 'IOWA', 'SR', '6-5', 314, 51, 24, 24.6, 312, None),
 ('thompkins', 'Devan Thompkins', 'DT', 'BAMA', 'SR', '6-5', 300, 52, None, None, 8, 1180295),
 ('fjohnson', 'Fred Johnson', 'LB', 'SC', 'JR', '6-3', 241, 53, None, None, 648, 50310492),
 ('dstone', 'David Stone', 'DT', 'OU', 'JR', '6-3', 315, 55, 23, 34.4, 522, 50312233),
 ('daley', 'John Henry Daley', 'EDGE', 'MICH', 'SR', '6-5', 252, 68, 48, 86.8, 418, 1207835),
 ('jefferson', 'Jett Jefferson', 'CB', 'MSST', 'JR', '6-1', 200, 56, None, None, 430, 1239770),
 ('rojas', 'Tony Rojas', 'LB', 'PSU', 'JR', '6-2', 236, 57, None, None, 539, 2001180),
 ('hubbard', 'Bray Hubbard', 'S', 'BAMA', 'SR', '6-2', 215, 77, None, None, 8, 2000357),
 ('brahmer', 'Benjamin Brahmer', 'TE', 'PSU', 'SR', '6-7', 250, 58, None, None, 539, 2001490),
 ('mascoe', 'Bo Mascoe', 'CB', 'TEX', 'SR', '5-11', 199, 59, None, None, 703, 2000233),
 # On NFL Draft Buzz's top 50 or WalterFootball's 61 to 90, outside WalterFootball's top 60
 ('cgreen', 'Cayden Green', 'OT', 'MIZ', 'SR', '6-5', 324, None, 10, 38.2, 434, None),
 ('ccole', 'Chris Cole', 'LB', 'UGA', 'JR', '6-3', 235, None, 14, 17.7, 257, 50311181),
 ('maiava', 'Jayden Maiava', 'QB', 'USC', 'SR', '6-4', 230, 88, 34, 62.2, 657, 1177721),
 ('jscott', 'Justin Scott', 'DT', 'MIA', 'JR', '6-4', 303, None, 33, 50.0, 415, 50312162),
 ('sayin', 'Julian Sayin', 'QB', 'OSU', 'JR', '6-1', 214, None, 35, 29.0, 518, 50310418),
 ('hardy', 'Ahmad Hardy', 'RB', 'MIZ', 'JR', '5-10', 210, None, 36, 57.7, 434, None),
 ('uiagalelei', 'Matayo Uiagalelei', 'EDGE', 'ORE', 'SR', '6-5', 265, 63, 40, 52.0, 529, 2002224),
 ('siereveld', 'Austin Siereveld', 'OT', 'OSU', 'SR', '6-5', 327, 91, 44, 56.8, 518, None),
 ('pieper', 'Kade Pieper', 'IOL', 'IOWA', 'SR', '6-3', 298, 74, 42, 30.8, 312, None),
 ('holmes', 'A.J. Holmes Jr.', 'DT', 'TTU', 'SR', '6-3', 300, 29, 43, 48.6, 700, 1177461),
 ('asimmons', 'Austin Simmons', 'QB', 'MIZ', 'SR', '6-4', 220, 21, 12, 17.7, 434, 1211842),
 ('zbrown', 'Zabien Brown', 'CB', 'BAMA', 'JR', '6-2', 196, 76, None, None, 8, 50310416),
 ('lubin', 'Clev Lubin', 'EDGE', 'LOU', 'SR', '6-3', 260, None, 46, 53.6, 367, 1178133),
 ('balexander', 'Bear Alexander', 'DT', 'ORE', 'SR', '6-3', 316, 61, None, None, 529, 1174428),
 ('craver', 'Mario Craver', 'WR', 'TAMU', 'JR', '5-9', 180, 65, None, None, 697, 50309831),
 ('sbrown', 'Sammy Brown', 'LB', 'CLEM', 'JR', '6-2', 235, 70, None, None, 147, 50304691),
 ('beers', 'Rocky Beers', 'TE', 'OU', 'SR', '6-5', 240, 71, None, None, 522, 1133813),
 ('rawls', "Ja'Bril Rawls", 'CB', 'FSU', 'SR', '6-1', 178, 54, None, None, 234, 2000814),
 ('leavitt', 'Sam Leavitt', 'QB', 'LSU', 'JR', '6-2', 207, 79, None, None, 365, 2000773),
 ('montgomery', 'Luke Montgomery', 'IOL', 'OSU', 'SR', '6-5', 313, 86, None, None, 518, None),
]

SCHOOLS = {
 'OSU': ['Ohio State', '#BB0000', '#666666', 194], 'TEX': ['Texas', '#BF5700', '#FFFFFF', 251], 'ND': ['Notre Dame', '#0C2340', '#C99700', 87],
 'IND': ['Indiana', '#990000', '#EEEDEB', 84], 'SC': ['South Carolina', '#73000A', '#000000', 2579], 'UGA': ['Georgia', '#BA0C2F', '#000000', 61],
 'MIA': ['Miami', '#005030', '#F47321', 2390], 'ORE': ['Oregon', '#154733', '#FEE123', 2483], 'RUT': ['Rutgers', '#CC0033', '#5F6A72', 164],
 'LSU': ['LSU', '#461D7C', '#FDD023', 99], 'MISS': ['Ole Miss', '#14213D', '#CE1126', 145], 'TENN': ['Tennessee', '#FF8200', '#FFFFFF', 2633],
 'BAMA': ['Alabama', '#9E1B32', '#828A8F', 333], 'MSST': ['Mississippi State', '#660000', '#FFFFFF', 344], 'CLEM': ['Clemson', '#F56600', '#522D80', 228],
 'MICH': ['Michigan', '#00274C', '#FFCB05', 130], 'MINN': ['Minnesota', '#7A0019', '#FFCC33', 135], 'ASU': ['Arizona State', '#8C1D40', '#FFC627', 9],
 'FSU': ['Florida State', '#782F40', '#CEB888', 52], 'UF': ['Florida', '#0021A5', '#FA4616', 57], 'VT': ['Virginia Tech', '#630031', '#CF4420', 259],
 'OKST': ['Oklahoma State', '#FF7300', '#000000', 197], 'OU': ['Oklahoma', '#841617', '#FDF9D8', 201], 'IOWA': ['Iowa', '#000000', '#FFCD00', 2294],
 'MIZ': ['Missouri', '#000000', '#F1B82D', 142], 'TTU': ['Texas Tech', '#CC0000', '#000000', 2641], 'LOU': ['Louisville', '#AD0000', '#000000', 97],
 'UTAH': ['Utah', '#CC0000', '#FFFFFF', 254], 'TAMU': ['Texas A&M', '#500000', '#FFFFFF', 245], 'PSU': ['Penn State', '#041E42', '#FFFFFF', 213], 'USC': ['USC', '#990000', '#FFC72C', 30],
}

# announced returns to school for 2027 (checked 2026-12-17): key -> (date, outlet, url)
RETURNING = {
 'dmoore': ('2026-12-15', 'ESPN', 'https://www.espn.com/college-football/story/_/id/47611257/qb-dante-moore-opts-nfl-draft-returning-oregon'),
 'sayin': ('2026-12-13', 'Cleveland 19 News, citing ESPN', 'https://www.cleveland19.com/2026/12/13/report-julian-sayin-staying-ohio-state/'),
 'sellers': ('2026-12-14', 'WRDW', 'https://www.wrdw.com/2026/12/15/lanorris-sellers-returning-south-carolina-final-season/'),
}
# on the NFL.com 2027 underclassmen tracker as of 2026-12-17
DECLARED = {'rcw', 'hampton', 'heldt', 'tgreen', 'gjohnson', 'asimmons', 'dstone', 'mestemaker', 'rojas', 'stewart', 'swain'}
DECLARED_ASOF = '2026-12-17'

KEYS = ['g', 'pc', 'pa', 'py', 'ptd', 'pint', 'ra', 'ry', 'rtd', 'rec', 'rey', 'retd', 'tk', 'tfl', 'sk', 'int', 'pbu', 'qbh', 'ff']
stats = {}
for line in (HERE / 'draft_stats.txt').read_text().splitlines():
    if not line.strip():
        continue
    k, js = line.split(' ', 1)
    d = json.loads(js)
    stats[k] = {x: d[x] for x in KEYS if d.get(x)}

# 2026 first-round slot values, four-year totals, from PlainStats' rookie scale (data/rookie_scale.py, built from
# real 2026 signings and the CBA minimum salaries in data/cba.json). Pick 33 is the first pick of round 2.
sys.path.insert(0, str(pathlib.Path(__file__).parent))
from rookie_scale import rookie_deal
SLOT26 = [rookie_deal(k, 2026)['total'] for k in range(1, 33)]
SLOT33 = rookie_deal(33, 2026)['total']

assert all(r[3] in SCHOOLS for r in P), [r[0] for r in P if r[3] not in SCHOOLS]
assert len({r[0] for r in P}) == len(P), 'duplicate key'
espn = {}
for line in (HERE / 'draft_espn.txt').read_text().splitlines():
    if line.strip():
        k, v = line.split()
        espn[k] = int(v)
# Automatic values from tools/draft_refresh.py (run daily by tools/refresh.sh): WalterFootball ranks and update date,
# NFL.com declarations and cfbstats season totals. They replace the hand-kept values above when present; the hand rows
# stay the fallback, and still hold everything a script cannot read (Draft Buzz ranks, size, ids, RETURNING).
AUTO_FILE = HERE / 'draft_auto.json'
AUTO = json.loads(AUTO_FILE.read_text()) if AUTO_FILE.exists() else {}
if AUTO.get('walter', {}).get('ranks'):
    wr = AUTO['walter']['ranks']
    P = [r[:7] + (wr.get(r[0]),) + r[8:] for r in P]
    if AUTO['walter'].get('updated'):
        BOARD_DATES['w'] = AUTO['walter']['updated']
if AUTO.get('declared', {}).get('keys'):
    DECLARED = DECLARED | set(AUTO['declared']['keys'])
    DECLARED_ASOF = AUTO['declared'].get('checked', DECLARED_ASOF)
for k, v in (AUTO.get('stats', {}).get('players') or {}).items():
    stats[k] = {x: v[x] for x in KEYS if v.get(x)}
if AUTO.get('stats', {}).get('thru'):
    STATS_THRU = AUTO['stats']['thru']
ASOF = max([ASOF] + [AUTO[s].get('checked', '') for s in ('walter', 'declared', 'stats') if s in AUTO])

assert set(RETURNING) <= {r[0] for r in P} and DECLARED <= {r[0] for r in P}, 'RETURNING / DECLARED key not in P'
out = []
missing = []
returning = []
for (k, n, grp, sch, cls, ht, wt, w, b, a, tid, pid) in P:
    if k in RETURNING:
        d, outlet, url = RETURNING[k]
        returning.append({'id': k, 'name': n, 'grp': grp, 'sch': sch, 'date': d, 'src': outlet, 'url': url})
        continue
    st = stats.get(k)
    if pid and not st:
        missing.append(k)
    r = {'id': k, 'name': n, 'grp': grp, 'sch': sch, 'cls': cls, 'ht': ht, 'wt': wt, 'w': w, 'b': b, 'a': a}
    if st:
        r['st'] = st
    if k in espn:
        r['espn'] = espn[k]
    if pid:
        r['src'] = f'https://cfbstats.com/2026/player/{tid}/{pid}/index.html'
    if k in DECLARED:
        r['dec'] = 1
    out.append(r)

doc = {
 'asOf': ASOF,
 'statsThru': STATS_THRU,
 'draft': {'year': 2027, 'dates': 'April 29 to May 1, 2027', 'place': 'Washington, D.C.'},
 'boards': [
   {'id': 'w', 'name': 'WalterFootball', 'updated': BOARD_DATES['w'], 'url': 'https://walterfootball.com/nfldraftbigboard2027.php'},
   {'id': 'b', 'name': 'NFL Draft Buzz', 'updated': BOARD_DATES['b'], 'url': 'https://www.nfldraftbuzz.com/buzzbigboard'},
 ],
 'schools': SCHOOLS,
 'slot26': SLOT26,
 'slot26r2first': SLOT33,
 'traded': [
   {'orig': 'IND', 'own': 'NYJ', 'note': 'Sauce Gardner trade'},
   {'orig': 'LAR', 'own': 'CLE', 'note': 'Myles Garrett trade'},
   {'orig': 'DAL', 'own': 'NYJ', 'swap': 'GB', 'note': 'Quinnen Williams trade: the Jets get the earlier of the Cowboys\' own pick and the Packers\' pick Dallas holds'},
   {'orig': 'GB', 'own': 'DAL', 'swap': 'DAL', 'note': 'Micah Parsons trade'},
   {'orig': 'JAX', 'own': 'PHI', 'note': 'Jordan Davis trade'},
 ],
 'sources': [
   ['WalterFootball 2027 big board', 'https://walterfootball.com/nfldraftbigboard2027.php'],
   ['NFL Draft Buzz big board', 'https://www.nfldraftbuzz.com/buzzbigboard'],
   ['cfbstats: 2026 college stats', 'https://cfbstats.com/2026/team/index.html'],
   ['PlainStats rookie scale, built from 2026 signings reported by NFL.com and team news', 'https://www.nfl.com/news/2026-nfl-draft-first-round-pick-signing-tracker'],
   ['Wikipedia: 2027 NFL draft traded picks', 'https://en.wikipedia.org/wiki/2027_NFL_draft'],
   ['NFL.com 2027 underclassmen tracker (declared players)', 'https://www.nfl.com/news/2027-nfl-draft-underclassmen-tracker-which-college-football-players-intend-to-enter'],
 ],
 'declaredAsOf': DECLARED_ASOF,
 'returning': sorted(returning, key=lambda r: r['date'], reverse=True),
 'prospects': out,
}
OUT.write_text(json.dumps(doc, separators=(',', ':')))
print(len(out), 'prospects;', len(returning), 'returning to school;', 'missing stats:', missing, 'missing espn:', [r['id'] for r in out if 'espn' not in r], '->', OUT, OUT.stat().st_size, 'bytes')
