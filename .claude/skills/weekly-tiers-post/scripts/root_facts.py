"""Facts sheet for a who-to-root-for post: data/projections.json "root" (PlainStats Elo model, never betting lines).

  python3 -I .claude/skills/weekly-tiers-post/scripts/root_facts.py [TEAM]

Prints the week's games by total playoff-chance swing (the order of the playoff picture page), every team in the race with
its own game (chance with a win / loss) and its top outside games (chance if that team wins / if not, swing in points),
the biggest outside swings in the league and hook candidates (an outside game worth more than the team's own game).
Quote only numbers from this sheet. Standalone (python3 -I ignores the script folder)."""
import json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
P = json.load(open(ROOT / 'data' / 'projections.json'))
R = P.get('root') or {}; RT = R.get('teams') or {}; T = P['teams']
G = {g[0]: g for g in R.get('games') or []}
NT = {t['id']: t for t in json.load(open(ROOT / 'data' / 'nfl.json'))['teams']}
nick = lambda k: NT[k]['name']
rec = lambda k: f"{T[k]['w']}-{T[k]['l']}" + (f"-{T[k]['t']}" if T[k].get('t') else '')
only = sys.argv[1].upper() if len(sys.argv) > 1 else None
if not R:
    sys.exit('projections.json has no "root" guide (season over, or an old file)')
print(f"asOf {P['asOf']} · thru Week {P['thru']} · {P['sims']:,} sims · guide for week(s) {R.get('weeks')}")
print(f"Static page to link: /weekly/playoff-picture-week-{P['thru']} (check weekly/ has it)\n")
moved = {}
for k, x in RT.items():
    for r in (x.get('own') or []) + (x.get('root') or []):
        moved.setdefault(r[0], set()).add(k)
print('GAMES by total swing (points summed over teams):')
for i, g in enumerate(sorted(G.values(), key=lambda g: -g[4]), 1):
    fav = g[1] if g[3] >= .5 else g[2]
    print(f"{i:2}. {nick(g[2])} at {nick(g[1])}: {g[4]:.1f} pts, moves {len(moved.get(g[0], ()))} teams; model picks {nick(fav)} {round(max(g[3], 1 - g[3]) * 100)}%")
print('\nRACE (0.05% to 99.95%):')
hooks = []
for k in sorted(RT, key=lambda k: -T[k]['po']):
    po = T[k]['po']; x = RT[k]
    if only and k != only or not 0.05 <= po < 99.95:
        continue
    own = (x.get('own') or [None])[0]
    os_ = f"own: {own[1]}% win / {own[2]}% loss ({own[1] - own[2]:+.1f})" if own else 'bye'
    print(f"{k:3} {nick(k):10} {rec(k):7} {NT[k]['div']:9} playoffs {po}%  {os_}")
    for gid, fav, yes, no in x.get('root') or []:
        g = G[gid]; other = g[2] if g[1] == fav else g[1]
        print(f"      root for {nick(fav)} over {nick(other)}: {yes}% if they win, {no}% if not ({yes - no:+.1f})")
        if own and yes - no > own[1] - own[2]:
            hooks.append(f"{nick(k)}: {nick(fav)} over {nick(other)} ({yes - no:+.1f}) is worth more than their own game ({own[1] - own[2]:+.1f})")
L = sorted(((r[2] - r[3], k, r) for k, x in RT.items() for r in x.get('root') or []), key=lambda t: -t[0])[:10]
print('\nBIGGEST OUTSIDE SWINGS:')
for sw, k, (gid, fav, yes, no) in L:
    g = G[gid]; other = g[2] if g[1] == fav else g[1]
    print(f"  {nick(k)} ({rec(k)}, {T[k]['po']}%): root for {nick(fav)} ({rec(fav)}) over {nick(other)}: {yes}% / {no}% ({sw:+.1f})")
print('\nHOOK CANDIDATES (outside game worth more than their own):')
print('\n'.join('  ' + h for h in hooks) or '  none')
