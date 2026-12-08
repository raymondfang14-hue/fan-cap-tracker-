#!/usr/bin/env python3
"""Weekly Cloudflare traffic for plainstatsnfl.com, as a Markdown section for the Monday Search Console issue.

Two parts, both from Cloudflare's GraphQL Analytics API (free plan):
  Visitors  Cloudflare Web Analytics (the browser beacon: real page loads, bots mostly left out): visits and page views
            for the last 7 full days (UTC) and the 7 before, by day, top pages, referrers and device type.
  Crawlers  zone HTTP requests by user agent, grouped into named bots (Googlebot on its own line), for as many of the
            last 7 days as the plan's API keeps. This is how the audit sees whether Google is crawling the site.

  CF_ANALYTICS_TOKEN=... CLOUDFLARE_ACCOUNT_ID=... python3 -I tools/cf_report.py --out cf.md [--prev last_issue.md]

The token is read-only: Account > Account Analytics > Read and Zone > Analytics > Read (zone plainstatsnfl.com); it is
the GitHub secret CF_ANALYTICS_TOKEN, never the deploy token. A part that Cloudflare refuses prints the error in its
place, so the rest of the Monday issue still posts. The last line is a <!-- cf-summary {...} --> comment that next
week's run reads (--prev) for the week-over-week change in Googlebot requests.
"""
import argparse, datetime as dt, json, os, re, sys, urllib.error, urllib.request

API = 'https://api.cloudflare.com/client/v4'
ZONE = 'plainstatsnfl.com'
UA = {'User-Agent': 'PlainStats-report/1.0 (+https://www.plainstatsnfl.com)'}

# Named crawlers, first match wins. The rest are "Other bots" (bot-like words) or "Browsers and other".
BOTS = [('Googlebot', r'googlebot|google-inspectiontool|googleother|storebot-google|adsbot-google|google-extended'),
        ('Bingbot', r'bingbot|bingpreview|msnbot'), ('Applebot', r'applebot'), ('YandexBot', r'yandex'),
        ('DuckDuckBot', r'duckduckbot|duckassistbot'), ('Baidu', r'baiduspider'),
        ('ChatGPT (OpenAI)', r'gptbot|chatgpt-user|oai-searchbot'), ('Claude (Anthropic)', r'claudebot|claude-user|claude-searchbot|anthropic'),
        ('Perplexity', r'perplexity'), ('Meta', r'facebookexternalhit|meta-externalagent|facebookcatalog'),
        ('KakaoBot', r'kakaotalk|kakaobot'), ('X / Twitter', r'twitterbot'), ('ByteDance', r'bytespider|tiktok'),
        ('SEO tools (Ahrefs, Semrush, Moz)', r'ahrefs|semrush|mj12bot|dotbot|rogerbot'), ('Common Crawl', r'ccbot')]
BOTLIKE = re.compile(r'bot|crawl|spider|slurp|fetch|scan|http-client|python|curl|wget|go-http|headless|preview', re.I)


def gql(token, query, variables):
    req = urllib.request.Request(API + '/graphql', data=json.dumps({'query': query, 'variables': variables}).encode(),
                                 headers={**UA, 'Authorization': f'Bearer {token}', 'Content-Type': 'application/json'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f'HTTP {e.code}: {e.read()[:300].decode("utf-8", "replace")}')
    if out.get('errors'):
        raise RuntimeError('; '.join(e.get('message', str(e)) for e in out['errors'])[:400])
    return out['data']


def zone_tag(token):
    req = urllib.request.Request(f'{API}/zones?name={ZONE}', headers={**UA, 'Authorization': f'Bearer {token}'})
    with urllib.request.urlopen(req, timeout=30) as r:
        res = json.load(r).get('result') or []
    if not res:
        raise RuntimeError(f'the token cannot see the zone {ZONE} (give it Zone > Analytics > Read on it)')
    return res[0]['id']


RUM = """query($a: String!, $since: Time!, $until: Time!, $host: String!) { viewer { accounts(filter: {accountTag: $a}) {
  days: rumPageloadEventsAdaptiveGroups(limit: 100, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host}, orderBy: [date_ASC]) {
    count sum { visits } dimensions { date } }
  pages: rumPageloadEventsAdaptiveGroups(limit: 15, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host}, orderBy: [sum_visits_DESC]) {
    count sum { visits } dimensions { requestPath } }
  refs: rumPageloadEventsAdaptiveGroups(limit: 12, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host}, orderBy: [sum_visits_DESC]) {
    count sum { visits } dimensions { refererHost } }
  devices: rumPageloadEventsAdaptiveGroups(limit: 10, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host}, orderBy: [sum_visits_DESC]) {
    count sum { visits } dimensions { deviceType } }
} } }"""

UAQ = """query($z: String!, $since: Time!, $until: Time!) { viewer { zones(filter: {zoneTag: $z}) {
  httpRequestsAdaptiveGroups(limit: 1000, filter: {datetime_geq: $since, datetime_lt: $until}, orderBy: [count_DESC]) {
    count dimensions { userAgent } }
} } }"""


def iso(d):
    return d.strftime('%Y-%m-%dT%H:%M:%SZ')


def visits(rows):
    return sum((r.get('sum') or {}).get('visits') or 0 for r in rows), sum(r.get('count') or 0 for r in rows)


def change(now, before):
    d = now - before
    return f'{d:+,}' + (f' ({d / before:+.0%})' if before else '')


def label(day):
    return dt.date.fromisoformat(day).strftime('%a %b %-d')


def rum_section(token, acct, start, end):
    host = '%' + ZONE
    week = gql(token, RUM, {'a': acct, 'since': iso(start), 'until': iso(end), 'host': host})['viewer']['accounts'][0]
    prev = gql(token, RUM, {'a': acct, 'since': iso(start - dt.timedelta(days=7)), 'until': iso(start), 'host': host})['viewer']['accounts'][0]
    v, pv = visits(week['days'])
    v0, pv0 = visits(prev['days'])
    out = [f'- Visits: **{v:,}** (was {v0:,}, {change(v, v0)}); page views: **{pv:,}** (was {pv0:,}); '
           f'{pv / v:.1f} page views a visit' if v else f'- Visits: **0** (was {v0:,}); page views: **{pv:,}**', '']
    out += ['| Day | Visits | Page views |', '|---|---:|---:|']
    out += [f"| {label(r['dimensions']['date'])} | {r['sum']['visits']:,} | {r['count']:,} |" for r in week['days']]
    def table(title, col, key, rows, blank):
        t = ['', f'**{title}**', '', f'| {col} | Visits | Page views |', '|---|---:|---:|']
        name = lambda v: '(inside the site: clicks between pages)' if v and v.endswith(ZONE) else (v or blank)
        t += [f"| {name(r['dimensions'][key])} | {r['sum']['visits']:,} | {r['count']:,} |" for r in rows]
        return t if rows else ['', f'**{title}**: none']
    out += table('Top pages, by visits', 'Page', 'requestPath', week['pages'], '–')
    out += table('Referrers, by visits', 'Referrer', 'refererHost', week['refs'], '(none: typed, app or bookmark)')
    out += table('Device type', 'Device', 'deviceType', week['devices'], '–')
    return out, {'visits': v, 'pageviews': pv}


def bot_name(agent):
    for name, rx in BOTS:
        if re.search(rx, agent or '', re.I):
            return name
    return 'Other bots and scripts' if BOTLIKE.search(agent or '') or not agent else 'Browsers and other'


def crawl_section(token, end, prev_google):
    z = zone_tag(token)
    err = None
    for days in (7, 3, 1):   # the free plan's API keeps only a few days of request logs
        try:
            rows = gql(token, UAQ, {'z': z, 'since': iso(end - dt.timedelta(days=days)), 'until': iso(end)})['viewer']['zones'][0]['httpRequestsAdaptiveGroups']
            break
        except RuntimeError as e:
            err = e
    else:
        raise err
    tot, by = 0, {}
    for r in rows:
        n = r['count']
        tot += n
        k = bot_name(r['dimensions'].get('userAgent'))
        by[k] = by.get(k, 0) + n
    g = by.get('Googlebot', 0)
    per_day = round(g / days)
    trend = f' (was {prev_google:,} a day last week)' if prev_google is not None else ''
    out = [f'Requests to {ZONE} by user agent, last {days} day{"s" if days > 1 else ""} to {end:%b %-d} (the longest window the plan keeps), '
           f'{tot:,} in all. Googlebot: **{g:,}** requests, **{per_day:,} a day**{trend}.', '',
           '| Who | Requests | Share |', '|---|---:|---:|']
    out += [f'| {k} | {n:,} | {n / tot:.1%} |' for k, n in sorted(by.items(), key=lambda x: -x[1])]
    return out, {'googlebot_per_day': per_day, 'crawl_days': days, 'requests': tot}


def prev_summary(path):
    if not path or not os.path.exists(path):
        return {}
    m = re.search(r'<!-- cf-summary (\{.*?\}) -->', open(path, encoding='utf-8').read())
    return json.loads(m.group(1)) if m else {}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--out')
    ap.add_argument('--prev', help="last week's issue (Markdown), for the change in Googlebot requests")
    a = ap.parse_args()
    token, acct = os.environ.get('CF_ANALYTICS_TOKEN'), os.environ.get('CLOUDFLARE_ACCOUNT_ID')
    if not token or not acct:
        sys.exit('CF_ANALYTICS_TOKEN and CLOUDFLARE_ACCOUNT_ID must be set')
    end = dt.datetime.combine(dt.datetime.now(dt.timezone.utc).date(), dt.time(), dt.timezone.utc)   # midnight UTC today
    start = end - dt.timedelta(days=7)
    summary = {'date': end.date().isoformat()}
    lines = [f'## Visitors, {start:%b %-d} to {end - dt.timedelta(days=1):%b %-d} (Cloudflare Web Analytics)', '',
             'Page loads counted by the Cloudflare beacon in the browser, so most bots are left out. Compared with the 7 days before.', '']
    try:
        part, s = rum_section(token, acct, start, end)
        lines += part
        summary.update(s)
    except Exception as e:   # one refused part must not stop the Monday issue
        lines.append(f'Cloudflare did not answer the Web Analytics query: `{e}`')
    lines += ['', '## Crawlers (Cloudflare requests by user agent)', '']
    try:
        part, s = crawl_section(token, end, prev_summary(a.prev).get('googlebot_per_day'))
        lines += part
        summary.update(s)
    except Exception as e:
        lines.append(f'Cloudflare did not answer the request-log query: `{e}`')
    lines += ['', f'<!-- cf-summary {json.dumps(summary, separators=(",", ":"))} -->', '']
    text = '\n'.join(lines)
    if a.out:
        open(a.out, 'w', encoding='utf-8').write(text)
    else:
        print(text)


if __name__ == '__main__':
    main()
