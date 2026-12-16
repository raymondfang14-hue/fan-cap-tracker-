#!/usr/bin/env python3
"""Weekly Cloudflare traffic for plainstatsnfl.com, as a Markdown section for the Monday Search Console issue.

Two parts, both from Cloudflare's GraphQL Analytics API (free plan):
  Visitors  Cloudflare Web Analytics (the browser beacon: real page loads, bots mostly left out): visits and page views
            for the last 7 full days (UTC) and the 7 before, by day, top pages, referrers and device type, with a best count of
            people that sets apart desktop visits with no referrer (mostly one-page script visits in December 2026).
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

# Likely-automated share of the beacon's visits (Dec 16 playbook, move 7: 799 of 843 visits Dec 8 to 14 were desktop, no referrer,
# one page each). Grouped by device and referrer together; the split itself is done in Python (split_visits()).
SPLIT = """query($a: String!, $since: Time!, $until: Time!, $host: String!) { viewer { accounts(filter: {accountTag: $a}) {
  g: rumPageloadEventsAdaptiveGroups(limit: 500, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host}, orderBy: [sum_visits_DESC]) {
    count sum { visits } dimensions { deviceType refererHost } }
} } }"""

# Who the suspect visits are, to tell a bot from a real reader. Separate query: if Cloudflare refuses a dimension, only this table is lost.
SUSPECT = """query($a: String!, $since: Time!, $until: Time!, $host: String!) { viewer { accounts(filter: {accountTag: $a}) {
  g: rumPageloadEventsAdaptiveGroups(limit: 500, filter: {datetime_geq: $since, datetime_lt: $until, requestHost_like: $host, deviceType: "desktop"}, orderBy: [sum_visits_DESC]) {
    count sum { visits } dimensions { refererHost userAgentBrowser userAgentOS countryName } }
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


def suspect(d):
    """Desktop with no referrer: how the bot-like traffic shows up in the beacon."""
    return (d.get('deviceType') or '').lower() == 'desktop' and not d.get('refererHost')


def split_visits(token, acct, start, end, host):
    """(suspect visits, suspect page views, other visits, other page views)."""
    rows = gql(token, SPLIT, {'a': acct, 'since': iso(start), 'until': iso(end), 'host': host})['viewer']['accounts'][0]['g']
    sus = [r for r in rows if suspect(r['dimensions'])]
    rest = [r for r in rows if not suspect(r['dimensions'])]
    return visits(sus) + visits(rest)


def human_section(token, acct, start, end, host):
    sv, spv, hv, hpv = split_visits(token, acct, start, end, host)
    sv0, _spv0, hv0, _hpv0 = split_visits(token, acct, start - dt.timedelta(days=7), start, host)
    out = ['', '**People vs. likely automated**', '',
           'Desktop visits with no referrer are counted apart: in December most of them were one page each, the pattern of a '
           'script rather than a reader. The rest (phones and tablets, and desktop visits that came from a link) is the best count of people.', '',
           '| | Visits | Was | Page views | Page views a visit |', '|---|---:|---:|---:|---:|',
           f'| People (best count) | **{hv:,}** | {hv0:,} ({change(hv, hv0)}) | {hpv:,} | {hpv / hv:.1f} |' if hv else f'| People (best count) | **0** | {hv0:,} | {hpv:,} | – |',
           f'| Desktop, no referrer | {sv:,} | {sv0:,} | {spv:,} | {spv / sv:.1f} |' if sv else f'| Desktop, no referrer | 0 | {sv0:,} | {spv:,} | – |']
    try:
        rows = gql(token, SUSPECT, {'a': acct, 'since': iso(start), 'until': iso(end), 'host': host})['viewer']['accounts'][0]['g']
        rows = [r for r in rows if not r['dimensions'].get('refererHost')][:8]
        if rows:
            out += ['', 'Desktop, no referrer, by browser, system and country (top 8):', '',
                    '| Browser | System | Country | Visits | Page views |', '|---|---|---|---:|---:|']
            out += [f"| {r['dimensions'].get('userAgentBrowser') or '–'} | {r['dimensions'].get('userAgentOS') or '–'} | "
                    f"{r['dimensions'].get('countryName') or '–'} | {r['sum']['visits']:,} | {r['count']:,} |" for r in rows]
    except Exception as e:
        out += ['', f'Cloudflare did not answer the browser and country query: `{e}`']
    return out, {'humans': hv, 'suspect': sv}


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
    summary = {'visits': v, 'pageviews': pv}
    try:
        part, s = human_section(token, acct, start, end, host)
        out = out[:2] + part + [''] + out[2:]   # right under the headline count, so the audit reads people first
        summary.update(s)
    except Exception as e:
        out += ['', f'Cloudflare did not answer the people vs. automated query: `{e}`']
    return out, summary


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
