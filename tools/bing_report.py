#!/usr/bin/env python3
"""Weekly Bing Webmaster Tools numbers for plainstatsnfl.com, as a Markdown section for the Monday Search Console issue.

From the Bing Webmaster API (JSON, read with an API key; Bing data trails by about 2 to 3 days, so "this week" is the
newest 7 days Bing has, compared with the 7 before):
  Traffic   clicks and impressions by day (GetRankAndTrafficStats)
  Searches  top searches by impressions, with clicks, click rate and average position (GetQueryStats)
  Pages     top pages by impressions (GetPageStats)
  Crawl     pages crawled, crawl errors, pages in Bing's index and HTTP answers by day (GetCrawlStats)

  BING_WEBMASTER_API_KEY=... python3 -I tools/bing_report.py --out bing.md

The key comes from Bing Webmaster Tools > Settings (gear) > API access > API Key, and is the GitHub secret
BING_WEBMASTER_API_KEY. BING_SITE (optional) names the site as Bing lists it; by default the verified site whose
address contains plainstatsnfl.com. A part that Bing refuses prints the error in its place (the key never appears in
the output), so the rest of the Monday issue still posts. The last line is a <!-- bing-summary {...} --> comment for the
weekly growth audit.
"""
import argparse, datetime as dt, json, os, re, sys, urllib.error, urllib.parse, urllib.request

API = 'https://ssl.bing.com/webmaster/api.svc/json/'
DOMAIN = 'plainstatsnfl.com'
UA = {'User-Agent': 'PlainStats-report/1.0 (+https://www.plainstatsnfl.com)'}


class Bing:
    def __init__(self, key):
        self.key = key

    def get(self, method, **params):
        q = urllib.parse.urlencode({**params, 'apikey': self.key})
        req = urllib.request.Request(f'{API}{method}?{q}', headers={**UA, 'Accept': 'application/json'})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                out = json.load(r)
        except urllib.error.HTTPError as e:
            body = e.read()[:300].decode('utf-8', 'replace')
            raise RuntimeError(f'{method}: HTTP {e.code}: {body}'.replace(self.key, '<key>'))
        except Exception as e:
            raise RuntimeError(f'{method}: {e}'.replace(self.key, '<key>'))
        return out.get('d', out) if isinstance(out, dict) else out


def day(v):
    """Bing dates look like /Date(1733558400000)/ or /Date(1733558400000-0800)/."""
    m = re.search(r'Date\((-?\d+)', str(v or ''))
    if m:
        return dt.datetime.fromtimestamp(int(m.group(1)) / 1000, dt.timezone.utc).date()
    try:
        return dt.date.fromisoformat(str(v)[:10])
    except ValueError:
        return None


def pick_site(bing):
    want = os.environ.get('BING_SITE')
    if want:
        return want
    sites = bing.get('GetUserSites') or []
    ok = [s for s in sites if DOMAIN in (s.get('Url') or '')]
    ok.sort(key=lambda s: (not s.get('IsVerified'), 'www.' in s['Url'], not s['Url'].startswith('https')))
    if not ok:
        listed = ', '.join(s.get('Url', '?') for s in sites) or 'none'
        raise RuntimeError(f'no site with {DOMAIN} in this Bing account (sites: {listed})')
    return ok[0]['Url']


def windows(dates):
    """The newest 7 days Bing has data for, and the 7 before."""
    end = max(dates)
    this = (end - dt.timedelta(days=6), end)
    prev = (end - dt.timedelta(days=13), end - dt.timedelta(days=7))
    return this, prev


def inside(d, w):
    return d is not None and w[0] <= d <= w[1]


def change(a, b):
    if not b:
        return 'new' if a else '–'
    return f'{(a - b) / b:+.0%}'


def fmt_w(w):
    return f'{w[0]:%b %-d} to {w[1]:%b %-d}'


def traffic_section(bing, site):
    rows = [(day(r.get('Date')), int(r.get('Clicks') or 0), int(r.get('Impressions') or 0))
            for r in bing.get('GetRankAndTrafficStats', siteUrl=site) or []]
    rows = [r for r in rows if r[0]]
    if not rows:
        return ['Bing has no click or impression data for the site yet.'], {}, None
    this, prev = windows([r[0] for r in rows])
    c1 = sum(r[1] for r in rows if inside(r[0], this)); i1 = sum(r[2] for r in rows if inside(r[0], this))
    c0 = sum(r[1] for r in rows if inside(r[0], prev)); i0 = sum(r[2] for r in rows if inside(r[0], prev))
    out = [f'Bing search, {fmt_w(this)} (the newest 7 days Bing has), against {fmt_w(prev)}: '
           f'**{i1:,} impressions** ({change(i1, i0)}, was {i0:,}) and **{c1:,} clicks** ({change(c1, c0)}, was {c0:,}).', '',
           '| Day | Impressions | Clicks |', '|---|---:|---:|']
    out += [f'| {d:%a %b %-d} | {i:,} | {c:,} |' for d, c, i in sorted(rows) if inside(d, this)]
    return out, {'impressions': i1, 'clicks': c1, 'impressions_prev': i0, 'clicks_prev': c0, 'through': this[1].isoformat()}, this


def ranked_section(bing, site, method, title, col, this, limit=15):
    rows = bing.get(method, siteUrl=site) or []
    agg = {}
    for r in rows:
        d = day(r.get('Date'))
        if this and d is not None and not inside(d, (this[0] - dt.timedelta(days=6), this[1])):
            continue   # keep about the newest week (Bing may bucket these by week)
        k = r.get('Query') or '–'
        a = agg.setdefault(k, [0, 0, 0.0])
        imp, clk = int(r.get('Impressions') or 0), int(r.get('Clicks') or 0)
        pos = float(r.get('AvgImpressionPosition') or 0)
        a[0] += imp; a[1] += clk
        if pos > 0:
            a[2] += pos * imp
    top = sorted(agg.items(), key=lambda x: (-x[1][0], -x[1][1]))[:limit]
    if not top:
        return ['', f'**{title}**: none in this window']
    out = ['', f'**{title}**', '', f'| {col} | Impressions | Clicks | Click rate | Avg. position |', '|---|---:|---:|---:|---:|']
    for k, (imp, clk, possum) in top:
        if method == 'GetPageStats':
            k = re.sub(r'^https?://(www\.)?' + re.escape(DOMAIN), '', k) or '/'
        pos = f'{possum / imp:.1f}' if imp and possum else '–'
        out.append(f'| {k.replace("|", "/")} | {imp:,} | {clk:,} | {clk / imp:.1%} | {pos} |' if imp else f'| {k} | 0 | {clk:,} | – | – |')
    return out


def crawl_section(bing, site):
    rows = [r for r in (bing.get('GetCrawlStats', siteUrl=site) or []) if day(r.get('Date'))]
    if not rows:
        return ['Bing has no crawl data for the site yet.'], {}
    rows.sort(key=lambda r: day(r['Date']))
    this, prev = windows([day(r['Date']) for r in rows])
    n = lambda k, w: sum(int(r.get(k) or 0) for r in rows if inside(day(r['Date']), w))
    last = rows[-1]
    before = [r for r in rows if day(r['Date']) <= this[1] - dt.timedelta(days=7)]
    idx, idx0 = int(last.get('InIndex') or 0), (int(before[-1].get('InIndex') or 0) if before else None)
    trend = f' (was {idx0:,} a week earlier)' if idx0 is not None else ''
    crawled, errors = n('CrawledPages', this), n('CrawlErrors', this)
    out = [f'Bing crawled **{crawled:,} pages** in {fmt_w(this)} (was {n("CrawledPages", prev):,}), with {errors:,} crawl errors. '
           f'Pages in Bing\'s index on {day(last["Date"]):%b %-d}: **{idx:,}**{trend}.', '',
           '| Day | Crawled | Errors | In index | 2xx | 301/302 | 4xx | 5xx | Blocked by robots.txt |', '|---|---:|---:|---:|---:|---:|---:|---:|---:|']
    for r in rows:
        if inside(day(r['Date']), this):
            g = lambda k: int(r.get(k) or 0)
            out.append(f'| {day(r["Date"]):%a %b %-d} | {g("CrawledPages"):,} | {g("CrawlErrors"):,} | {g("InIndex"):,} | {g("Code2xx"):,} | '
                       f'{g("Code301") + g("Code302"):,} | {g("Code4xx"):,} | {g("Code5xx"):,} | {g("BlockedByRobotsTxt"):,} |')
    return out, {'in_index': idx, 'crawled': crawled, 'crawl_errors': errors}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out')
    a = ap.parse_args()
    key = os.environ.get('BING_WEBMASTER_API_KEY')
    if not key:
        sys.exit('BING_WEBMASTER_API_KEY must be set')
    bing = Bing(key)
    lines = ['## Bing (Bing Webmaster Tools)', '']
    summary = {'date': dt.date.today().isoformat()}
    try:
        site = pick_site(bing)
    except Exception as e:
        lines += [f'Bing did not answer: `{e}`', '']
        site = None
    if site:
        lines += [f'Site: {site}. Bing\'s numbers trail by about 2 to 3 days. Bing search also feeds DuckDuckGo, Yahoo and ChatGPT search.', '']
        this = None
        try:
            part, s, this = traffic_section(bing, site)
            lines += part
            summary.update(s)
        except Exception as e:
            lines.append(f'Bing did not answer the traffic query: `{e}`')
        for method, title, col in (('GetQueryStats', 'Top Bing searches, newest week', 'Search'),
                                   ('GetPageStats', 'Top pages in Bing, newest week', 'Page')):
            try:
                lines += ranked_section(bing, site, method, title, col, this)
            except Exception as e:
                lines += ['', f'Bing did not answer {method}: `{e}`']
        lines += ['', '### Bing crawl', '']
        try:
            part, s = crawl_section(bing, site)
            lines += part
            summary.update(s)
        except Exception as e:
            lines.append(f'Bing did not answer the crawl query: `{e}`')
    lines += ['', f'<!-- bing-summary {json.dumps(summary, separators=(",", ":"))} -->', '']
    text = '\n'.join(lines)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(text)
    else:
        print(text)


if __name__ == '__main__':
    main()
