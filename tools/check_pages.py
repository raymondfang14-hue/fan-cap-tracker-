"""Smoke test for PlainStats: opens every main view at phone and desktop size, in light and dark mode,
and fails if a page throws a JavaScript error, a data file fails to load, or the page scrolls sideways.

Run:  python3 -I tools/check_pages.py [--shots DIR] [--url https://plainstatsnfl.com]
Needs: pip install playwright && python3 -m playwright install chromium
Without --url it serves this repo locally, so it tests what you are about to push.
"""
import argparse, asyncio, functools, http.server, json, os, re, sys, threading

VIEWS = ['/', '/news', '/team-ratings', '/team-tiers', '/usage-risers', '/usage-risers/all-players', '/team/kc', '/contracts', '/power-rankings', '/awards', '/big-board', '/scores', '/standings',
         '/projections', '/roster-builder', '/#offseason', '/trade-checker', '/trade-deadline', '/compare', '/cap-101', '/player-ratings', '/player-ratings/roles', '/player-ratings/pay-vs-play', '/player-ratings/rankings', '/player-ratings/traits', '/stats', '/player/patrick-mahomes-kc',
         # one sub-page from each section tab, and team sub-pages
         '/team-ratings/roster-ratings', '/team-tiers/offense-vs-defense', '/power-rankings/results-vs-roster', '/standings/playoff-seeds', '/projections/playoff-odds', '/projections/who-to-root-for',
         '/contracts/all-players', '/best-worst-contracts/all', '/rookie-contracts/all', '/cap-lab/spending-heatmap', '/free-agency/all', '/free-agency/franchise-tags',
         '/big-board/full', '/mock-draft/pick-owners', '/rookie-pay/savings', '/awards/how-it-works', '/team/kc/depth-chart', '/team/kc/roster',
         '/links/instagram']

SHARE_VIEWS = ['/team-ratings', '/team-tiers/offense-vs-defense', '/usage-risers', '/contracts/all-players', '/power-rankings', '/big-board/full']   # views whose charts and tables must each get a "Share this" button
SIZES = [(390, 844, 'phone'), (1280, 900, 'desktop')]
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Pages whose "Share" button must open a 1080x1350 image. The prospect is the first one in data/pageslugs.json so the check survives roster changes.
CARD_VIEWS = ['/player/patrick-mahomes-kc', '/team/kc', '/prospect/' + next(iter(json.load(open(os.path.join(ROOT, 'data', 'pageslugs.json')))['d'])).split('-', 1)[1]]
VIEWS += [v for v in CARD_VIEWS if v not in VIEWS]
# One player comparison page (/players/<a>-vs-<b>, built by build_seo.py), picked the same way so the check survives pair changes.
_vs = json.load(open(os.path.join(ROOT, 'data', 'pageslugs.json'))).get('v', {})
VIEWS += ['/players/' + sorted(_vs.values())[0]] if _vs else []
# The static weekly hub and its newest usage page (built by build_seo.py from data/weekly/).
_wk = sorted(f for f in os.listdir(os.path.join(ROOT, 'weekly')) if f.startswith('usage-risers-week-')) if os.path.isdir(os.path.join(ROOT, 'weekly')) else []
VIEWS += ['/weekly'] + (['/weekly/' + max(_wk, key=lambda f: int(re.sub(r'\D', '', f)))[:-5]] if _wk else [])


def serve():
    # Same routing as Vercel: clean .html URLs, and the rewrites in vercel.json send app paths to index.html.
    pats = []
    for r in json.load(open(os.path.join(ROOT, 'vercel.json'))).get('rewrites', []):
        if r.get('has'):  # the crawler-only rule (to api/page.js) needs a Vercel function; people get the plain rewrites
            continue
        p = re.sub(r':\w+\(([^)]+)\)', r'(\1)', r['source'])
        pats.append(re.compile('^' + re.sub(r':\w+', '[^/]+', p) + '$'))

    class Quiet(http.server.SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def translate_path(self, path):
            q = path.split('?')[0].split('#')[0]
            f = os.path.join(ROOT, q.lstrip('/'))
            if q != '/' and not os.path.exists(f):
                if os.path.exists(f + '.html'):
                    return f + '.html'
                if any(p.match(q) for p in pats):
                    return os.path.join(ROOT, 'index.html')
            return super().translate_path(path)
    s = http.server.ThreadingHTTPServer(('127.0.0.1', 0), functools.partial(Quiet, directory=ROOT))
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f'http://127.0.0.1:{s.server_address[1]}'


VIEW_LIMIT = 90   # seconds per view; a normal view takes a few, a share-card view up to ~35


async def main(args):
    from playwright.async_api import async_playwright
    base = (args.url or serve()).rstrip('/')
    problems = []
    async with async_playwright() as p:
        browser = await p.chromium.launch(executable_path=os.environ.get('PW_CHROMIUM') or None)   # PW_CHROMIUM: a browser already on the machine
        # The four modes (phone/desktop x light/dark) run at the same time, each in its own page: same checks, about a quarter of the time.
        async def new_page(w, h, size, scheme):
            page = await browser.new_page(viewport={'width': w, 'height': h}, color_scheme=scheme)
            page.on('pageerror', lambda e, s=size, c=scheme: problems.append(f'{s}/{c}: JS error: {e}'))
            page.on('response', lambda r, s=size, c=scheme: r.status >= 400 and '/data/' in r.url
                    and problems.append(f'{s}/{c}: {r.status} loading {r.url}'))
            if not args.url:  # local check: only this repo's files. Outside hosts (weather, ESPN images, analytics, fonts)
                # are not what is being checked, and on the GitHub runner they can stall a page (Nov 17: /scores hung).
                await page.route(lambda u: not u.startswith(base), lambda route: route.abort())
            return page

        async def run_mode(w, h, size, scheme):
            page = await new_page(w, h, size, scheme)
            hung = 0
            for v in VIEWS:
                if hung >= 2:  # two hangs in one mode: stop that mode rather than spend the job's time limit on it
                    problems.append(f'{size}/{scheme} {v} and the views after it: not checked (two views already hung)')
                    break
                # page.evaluate has no timeout of its own, so a page stuck in a script would hang the whole check
                # (and the workflow) without saying where. Cap each view and name it. A view that hangs once is tried
                # again in a fresh page (WARN, published anyway); hanging twice is a problem.
                for attempt in (1, 2):
                    try:
                        await asyncio.wait_for(check_view(page, v, size, scheme), VIEW_LIMIT)
                        if attempt == 2:
                            print(f'WARN {size}/{scheme} {v}: hung once, passed on the second try', flush=True)
                        break
                    except asyncio.TimeoutError:
                        print(f'HUNG {size}/{scheme} {v} (try {attempt})', flush=True)
                        try:
                            await asyncio.wait_for(page.close(), 10)
                        except Exception:
                            pass
                        page = await new_page(w, h, size, scheme)
                else:
                    problems.append(f'{size}/{scheme} {v}: page did not finish within {VIEW_LIMIT}s, twice (hung)')
                    hung += 1
            await page.close()

        async def check_view(page, v, size, scheme):
            await page.goto(base + v, wait_until='load')
            try:  # some pages keep polling (scores, weather), so networkidle can never come
                await page.wait_for_load_state('networkidle', timeout=5000)
            except Exception:
                pass
            await page.wait_for_timeout(600)
            wide = await page.evaluate('document.documentElement.scrollWidth - innerWidth')
            if wide > 1:
                problems.append(f'{size}/{scheme} {v}: page scrolls sideways by {wide}px')
            if v in SHARE_VIEWS:
                try:  # the buttons appear after the data loads and a short debounce, so wait for one instead of guessing
                    await page.wait_for_function("[...document.querySelectorAll('.ps-share')].some(b => b.offsetParent)", timeout=6000)
                except Exception:
                    problems.append(f'{size}/{scheme} {v}: no visible "Share this" button on any chart or table')
            if v in CARD_VIEWS:
                try:  # the button needs the data, then drawing the card needs the photo to load or time out
                    await page.wait_for_function("[...document.querySelectorAll('[data-card]')].some(b => b.offsetParent)", timeout=6000)
                    await page.evaluate("[...document.querySelectorAll('[data-card]')].find(b => b.offsetParent).click()")
                    await page.wait_for_function("document.querySelector('.ps-dlg[open] img') && document.querySelector('.ps-dlg[open] img').naturalWidth > 0", timeout=15000)
                    wh = await page.evaluate("[document.querySelector('.ps-dlg img').naturalWidth, document.querySelector('.ps-dlg img').naturalHeight]")
                    if wh != [1080, 1350]:
                        problems.append(f'{size}/{scheme} {v}: share card is {wh[0]}x{wh[1]}, expected 1080x1350')
                except Exception:
                    problems.append(f'{size}/{scheme} {v}: the Share button did not make a card')
                try:  # the carousel end slide from the same preview: same size, names the page
                    await page.evaluate("document.querySelector('.ps-dlg[open] [data-a=end]').click()")
                    await page.wait_for_function("document.querySelector('#ps-dlg-t').textContent === 'Carousel end slide' && document.querySelector('.ps-dlg[open] img').complete && document.querySelector('.ps-dlg[open] img').naturalWidth > 0", timeout=8000)
                    wh = await page.evaluate("[document.querySelector('.ps-dlg img').naturalWidth, document.querySelector('.ps-dlg img').naturalHeight]")
                    if wh != [1080, 1350]:
                        problems.append(f'{size}/{scheme} {v}: end slide is {wh[0]}x{wh[1]}, expected 1080x1350')
                except Exception:
                    problems.append(f'{size}/{scheme} {v}: "Make end slide" did not make a slide')
            if v == '/stats':  # the Season stats table must fill with player rows
                try:
                    await page.wait_for_function("document.querySelectorAll('#hs-table tbody tr').length > 5", timeout=6000)
                except Exception:
                    problems.append(f'{size}/{scheme} #stats: the Season stats table has no rows')
            if args.shots:
                os.makedirs(args.shots, exist_ok=True)
                await page.screenshot(path=os.path.join(args.shots, f"{v.strip('/#').replace('/', '_') or 'home'}-{size}-{scheme}.png"))
        await asyncio.gather(*(run_mode(w, h, size, scheme) for w, h, size in SIZES for scheme in ('light', 'dark')))
        await browser.close()
    for line in problems:
        print('FAIL', line)
    print(f'{len(VIEWS)} pages x {len(SIZES) * 2} modes checked, {len(problems)} problems')
    return 1 if problems else 0


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--shots', help='folder to save screenshots in')
    ap.add_argument('--url', help='test a live URL instead of this repo')
    sys.exit(asyncio.run(main(ap.parse_args())))
