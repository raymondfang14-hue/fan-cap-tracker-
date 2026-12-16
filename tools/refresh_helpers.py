"""Small helpers for tools/refresh.sh (the GitHub Actions nflverse refresh). Run with python3 -I.

  python3 -I tools/refresh_helpers.py final-week <games.csv> <season>     last week whose regular-season games are ALL final
  python3 -I tools/refresh_helpers.py played-week <games.csv> <season>    last week with ANY final game (Sunday night: the week in progress)
  python3 -I tools/refresh_helpers.py count-final <games.csv> <season> <week>   "final/total" for that week
  python3 -I tools/refresh_helpers.py snapshot <out.json>                  window.__pcSnapshot() from the built page (power ranks, week)
  python3 -I tools/refresh_helpers.py prev-ranks <old.json>                set data/season.json week from data/stats.json "thru", and
                                                                          prevRanks from the old snapshot when the week moved forward
  python3 -I tools/refresh_helpers.py plainscore                           window.__plainScores() from the built page -> data/plainscore.json
                                                                          (read by tools/build_seo.py; run build.sh first so index.html is current)
  python3 -I tools/refresh_helpers.py weekly                               power rankings and usage lists from the built page (window.__weeklyExport)
                                                                          plus data/tiers.json -> data/weekly/ (one snapshot per finished week,
                                                                          read by tools/build_seo.py for the /weekly pages; run build.sh first)
  python3 -I tools/refresh_helpers.py news-gids                            fill missing gsis ids (`gids`, one per name in `players`) in
                                                                          data/moves.json; prints the names it could not place
"""
import csv, functools, http.server, json, os, sys, threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def reg_games(path, season):
    return [g for g in csv.DictReader(open(path, encoding='utf-8')) if g['season'] == str(season) and g['game_type'] == 'REG']


def final(g):
    return g['home_score'] not in ('', 'NA') and g['away_score'] not in ('', 'NA')


def final_week(path, season):
    weeks = {}
    for g in reg_games(path, season):
        weeks.setdefault(int(g['week']), []).append(final(g))
    done = [w for w, f in weeks.items() if all(f)]
    return max(done) if done else 0


def played_week(path, season):
    w = [int(g['week']) for g in reg_games(path, season) if final(g)]
    return max(w) if w else 0


def from_page(ready, expr, frag=''):
    """Serve the repo, open the built index.html in Chromium, wait for <ready> and return the value of <expr>."""
    from playwright.sync_api import sync_playwright
    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as p:
            b = p.chromium.launch(executable_path=os.environ.get('PW_CHROMIUM') or None)
            page = b.new_page()
            page.goto(f'http://127.0.0.1:{srv.server_address[1]}/index.html{frag}')
            page.wait_for_function(ready, timeout=30000)
            val = page.evaluate(expr)
            b.close()
    finally:
        srv.shutdown()
    return val


def snapshot(out):
    snap = from_page('() => window.__pcSnapshot && window.__pcSnapshot().power.length === 32', '() => window.__pcSnapshot()', '#rankings')
    json.dump({'week': snap['week'], 'power': snap['power']}, open(out, 'w'))
    print('snapshot week', snap['week'], 'top 3', [t['id'] for t in snap['power'][:3]])


def plainscore():
    """PlainScore for every rated player, computed by the page itself so the static pages can never disagree with the app."""
    d = from_page('() => window.__plainScores && Object.keys(window.__plainScores().players).length > 300', '() => window.__plainScores()')
    out = os.path.join(ROOT, 'data', 'plainscore.json')
    json.dump(d, open(out, 'w'), separators=(',', ':'))
    print('plainscore: week', d['week'], '|', len(d['players']), 'players')


def week_final(week):
    """Every regular-season game of that week has a score in data/schedule.json."""
    games = [g for g in json.load(open(os.path.join(ROOT, 'data', 'schedule.json')))['games'] if g[1] == week]
    return bool(games) and all(g[6] is not None and g[7] is not None for g in games)


def weekly():
    """Snapshots for the static weekly pages, one file per kind and finished week in data/weekly/:
         usage-<w>.json   risers and fallers for every finished week (rewritten each run, so a stat correction reaches old weeks)
         power-<w>.json   power rankings, written only while the page's stats week is fully final; earlier weeks are never touched
         tiers-<w>.json   a copy of data/tiers.json (already built through the last fully final week)
         awards.json      the awards race as the page scores it, top 5 per award, rewritten every run (crawler text on /awards)
         draft-order.json the projected 2027 first round as the Draft page orders it (records, traded picks, top needs, model
                          pick), rewritten every run, for /draft/2027-nfl-draft-order and the team pages
         odds-<w>.json    the playoff model's season odds from data/projections.json (PlainStats Elo, no betting lines), saved
                          once every game through its week is final; earlier weeks are never touched
         picture-<w>.json the playoff picture after week w: seeds if the season ended today, playoff chances and the model's
                          who-to-root-for guide for the next week (data/projections.json "root"), saved only while every game
                          through week w is final and none after it is, so it is the picture between the two weeks
       Power rankings and tiers have no history in the data, so their weekly pages start from the first week saved here."""
    d = from_page('() => window.__weeklyExport && window.__pcSnapshot && window.__pcSnapshot().power.length === 32', '() => window.__weeklyExport()')
    out = os.path.join(ROOT, 'data', 'weekly')
    os.makedirs(out, exist_ok=True)
    dump = lambda name, obj: json.dump(obj, open(os.path.join(out, name), 'w'), separators=(',', ':'))
    for w, lists in (d.get('usage') or {}).items():
        dump(f'usage-{int(w)}.json', {'week': int(w), 'asOf': d.get('asOf'), 'min': d.get('min'), **lists})
    wk = d.get('week') or 0
    if d.get('draft') and len(d['draft'].get('picks') or []) == 32:  # draft-order.json: the projected 2027 first round, rewritten every run
        dump('draft-order.json', d['draft'])
        print('weekly: draft order, standings through week', d['draft'].get('week'))
    if d.get('awards'):  # awards.json: the newest awards race (top 5 per award), rewritten every run, for /awards' crawler text
        dump('awards.json', {'week': wk, 'asOf': d.get('asOf'), 'awards': d['awards']})
    if wk and len(d.get('power') or []) == 32 and week_final(wk):
        dump(f'power-{wk}.json', {'week': wk, 'asOf': d.get('asOf'), 'teams': d['power']})
        print('weekly: power rankings week', wk)
    else:
        print('weekly: power rankings not saved (week', wk, 'not final)')
    tiers = json.load(open(os.path.join(ROOT, 'data', 'tiers.json')))
    if tiers.get('thru') and week_final(tiers['thru']):
        dump(f"tiers-{tiers['thru']}.json", tiers)
    pj = json.load(open(os.path.join(ROOT, 'data', 'projections.json')))
    keep = ('w', 'l', 't', 'elo', 'eloRk', 'seed', 'pw', 'pl', 'po', 'dv', 'by', 'cf', 'sb', 'out')
    if pj.get('thru') and week_final(pj['thru']):
        dump(f"odds-{pj['thru']}.json", {'week': pj['thru'], 'asOf': pj.get('asOf'), 'sims': pj.get('sims'), 'source': pj.get('source'),
                                         'teams': {k: {f: v[f] for f in keep if f in v} for k, v in pj['teams'].items()}})
    sched = json.load(open(os.path.join(ROOT, 'data', 'schedule.json')))['games']
    later = any(g[1] > (pj.get('thru') or 0) and g[6] is not None and g[7] is not None for g in sched)
    if pj.get('thru') and pj.get('root') and week_final(pj['thru']) and not later:
        pk = ('w', 'l', 't', 'seed', 'po', 'dv', 'by', 'sb', 'out')
        dump(f"picture-{pj['thru']}.json", {'week': pj['thru'], 'asOf': pj.get('asOf'), 'sims': pj.get('sims'), 'source': pj.get('source'),
                                            'seedsNow': pj.get('seedsNow'), 'root': pj['root'],
                                            'teams': {k: {f: v[f] for f in pk if f in v} for k, v in pj['teams'].items()}})
        print('weekly: playoff picture week', pj['thru'])
    print('weekly: usage weeks', sorted(int(w) for w in d.get('usage') or {}), '| tiers week', tiers.get('thru'), '| odds week', pj.get('thru'))


def news_gids():
    """Give every news item a `gids` list, one gsis id per name in `players` ("" for coaches, people with no gsis id, or a name
    that cannot be placed). Player pages find their news by gid, never by name. A gid already written (by the news sweep) is
    kept. A missing one is taken from the trade's own `deal` record, else from the one roster row (data/nfl.json) or this
    season's stats row (data/history.json) with exactly that name, preferring a team the item names. Anything else is printed
    for the news sweep to fill in by hand (e.g. "Riq Woolen" in a headline, "Tariq Woolen" on the roster)."""
    dp = os.path.join(ROOT, 'data')
    mp = os.path.join(dp, 'moves.json')
    mv = json.load(open(mp))
    nfl = json.load(open(os.path.join(dp, 'nfl.json')))
    hist = json.load(open(os.path.join(dp, 'history.json')))
    cur = str(hist.get('current'))
    rows = {}
    for r in nfl['players']:
        if r[19]:
            rows.setdefault(r[0], {})[r[19]] = r[1]
    for p in hist['players']:
        s = (p.get('s') or {}).get(cur)
        if s:
            rows.setdefault(p['n'], {}).setdefault(p['id'], s.get('t'))
    filled, missing = 0, []
    for m in mv['moves']:
        names = m.get('players') or []
        old = list(m.get('gids') or [])
        gids = (old + [''] * len(names))[:len(names)]
        deal = {x['name']: x.get('gid') for side in (m.get('deal') or {}).values() for x in (side.get('players') or [])}
        for i, n in enumerate(names):
            if gids[i]:
                continue
            g = deal.get(n) or ''
            if not g:
                cand = rows.get(n, {})
                pref = [k for k, t in cand.items() if t in (m.get('teams') or [])]
                pick = pref if pref else list(cand)
                g = pick[0] if len(pick) == 1 else ''
            if g:
                gids[i] = g
                filled += 1
            else:
                missing.append(f"{m.get('iso')} {m.get('kind')}: {n}")
        if names and gids != old:
            m['gids'] = gids
    json.dump(mv, open(mp, 'w'), ensure_ascii=False, indent=1)
    print('news gids: filled', filled, '| not placed', len(missing))
    for x in missing:
        print('  ' + x)


def prev_ranks(old_path):
    sp = os.path.join(ROOT, 'data', 'season.json')
    season = json.load(open(sp))
    thru = json.load(open(os.path.join(ROOT, 'data', 'stats.json'))).get('thru')
    old = json.load(open(old_path)) if old_path and os.path.exists(old_path) else None
    if old and thru and old.get('week') and thru > old['week'] and len(old.get('power') or []) == 32:
        season['prevRanks'] = {t['id']: t['rank'] for t in old['power']}
        print('prevRanks set from week', old['week'])
    else:
        print('prevRanks kept (week did not move forward or no snapshot)')
    if thru:
        season['week'] = thru
    json.dump(season, open(sp, 'w'), separators=(',', ':'))


if __name__ == '__main__':
    cmd = sys.argv[1]
    if cmd == 'final-week':
        print(final_week(sys.argv[2], sys.argv[3]))
    elif cmd == 'played-week':
        print(played_week(sys.argv[2], sys.argv[3]))
    elif cmd == 'count-final':
        gs = [g for g in reg_games(sys.argv[2], sys.argv[3]) if int(g['week']) == int(sys.argv[4])]
        print(f"{sum(final(g) for g in gs)}/{len(gs)}")
    elif cmd == 'snapshot':
        snapshot(sys.argv[2])
    elif cmd == 'plainscore':
        plainscore()
    elif cmd == 'weekly':
        weekly()
    elif cmd == 'news-gids':
        news_gids()
    elif cmd == 'prev-ranks':
        prev_ranks(sys.argv[2] if len(sys.argv) > 2 else None)
    else:
        sys.exit('unknown command ' + cmd)
