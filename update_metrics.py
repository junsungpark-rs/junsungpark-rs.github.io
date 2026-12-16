#!/usr/bin/env python3
"""Refresh citation snapshots without paid APIs; preserve existing data on failures."""
import datetime as dt
import html
from html.parser import HTMLParser
import json
import os
from pathlib import Path
import re
import sys
import time
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen
from urllib.error import HTTPError, URLError

ROOT = Path(__file__).resolve().parent
PREFIX = 'window.RESEARCH_METRICS = '
FILE = ROOT / 'metrics.js'

class Papers(HTMLParser):
    def __init__(self):
        super().__init__(); self.dois = set()
    def handle_starttag(self, tag, attrs):
        a = dict(attrs)
        if tag == 'article' and a.get('data-doi'):
            self.dois.add(a['data-doi'].lower())

class Text(HTMLParser):
    def __init__(self):
        super().__init__(); self.parts = []
    def handle_data(self, value): self.parts.append(value)


def fetch(url):
    req = Request(url, headers={'User-Agent':'AcademicWebsiteMetrics/1.0 (public scholarly metadata)','Accept':'application/json, text/html;q=0.9'})
    with urlopen(req, timeout=15) as r:
        return r.read().decode('utf-8')


def lookup(doi):
    params = {'select':'id,doi,cited_by_count'}
    key = os.environ.get('OPENALEX_API_KEY','').strip()
    if key: params['api_key'] = key
    url = 'https://api.openalex.org/works/https://doi.org/'+quote(doi,safe='/')+'?'+urlencode(params)
    result = json.loads(fetch(url))
    actual = (result.get('doi') or '').lower().removeprefix('https://doi.org/')
    count = result.get('cited_by_count')
    if actual != doi or type(count) is not int or count < 0:
        raise ValueError('DOI mismatch or missing count')
    return {'count':count,'url':result.get('id') or 'https://openalex.org/','updated':dt.date.today().isoformat()}


def refresh_if(data, today):
    # Only auto-update sources where a journal-specific, explicitly year-labelled JIF can be parsed.
    # Other JIFs remain unchanged; use the linked sources and edit the journals map annually.
    name = 'Communications Earth & Environment'
    entry = data['journals'].get(name)
    if not entry: return
    try:
        parser = Text(); parser.feed(fetch('https://www.nature.com/commsenv/journal-impact'))
        text = ' '.join(' '.join(parser.parts).split())
        match = re.search(r'\bJournal Impact Factor\s*:\s*(\d+(?:\.\d+)?)\s*\((20\d{2})\)', text, re.I)
        if not match: raise ValueError('explicit JIF/year not found')
        value, year = float(match[1]), int(match[2])
        if not (0 <= value < 1000 and 2000 <= year < today.year): raise ValueError('unexpected metric')
        old = re.search(r'20\d{2}', entry['label'])
        if old and year < int(old[0]): raise ValueError('older metric year')
        entry.update(value=value,label=str(year),url='https://www.nature.com/commsenv/journal-impact')
        data['if_last_review'] = today.isoformat()
        print(f'{name}: JIF {value} ({year})')
    except Exception as exc:
        print(f'IF check failed ({type(exc).__name__}); previous value kept.')


def main():
    raw = FILE.read_text(encoding='utf-8').strip()
    if not raw.startswith(PREFIX) or not raw.endswith(';'): raise ValueError('Invalid metrics.js')
    data = json.loads(raw[len(PREFIX):-1]); parser = Papers(); parser.feed((ROOT/'index.html').read_text(encoding='utf-8'))
    today = dt.datetime.now(dt.timezone.utc).date(); success=0; failed=0
    for doi in sorted(parser.dois):
        try:
            data['citations'][doi]=lookup(doi);success+=1; print(f'{doi}: {data["citations"][doi]["count"]}')
        except HTTPError as exc:
            failed+=1; print(f'{doi}: HTTP {exc.code}; previous value retained')
            if exc.code in (401,403,429): print('Authentication/rate limit reached; stopping until next run.');break
        except (URLError, TimeoutError) as exc:
            failed+=1; print(f'{doi}: {type(exc).__name__}; previous value retained')
            if failed>=3 and success==0: break
        except Exception as exc:
            failed+=1; print(f'{doi}: {type(exc).__name__}; previous value retained')
        time.sleep(.35)
    if success: data['last_success']=today.isoformat()
    # JCR is annual; June–September monthly checks catch publication delays. Manual runs may force a check.
    if '--check-if' in sys.argv or (6 <= today.month <= 9 and today.day <= 3): refresh_if(data,today)
    out=PREFIX+json.dumps(data,ensure_ascii=False,indent=2)+';\n'
    if out.strip()!=raw:
        temp=FILE.with_suffix('.tmp');temp.write_text(out,encoding='utf-8');temp.replace(FILE)
    print(f'Citation refresh: {success}/{len(parser.dois)} retrieved; {failed} failed; cached results preserved.')
    summary=os.getenv('GITHUB_STEP_SUMMARY')
    if summary:
        with open(summary,'a',encoding='utf-8') as f:
            f.write(f'## Research metrics\nOpenAlex: {success}/{len(parser.dois)} retrieved. Previous values retained on failure.\n\nReview journal JIFs annually using the linked sources in metrics.js; only the explicit-year Nature publisher source is automatically checked.\n')

if __name__=='__main__': main()
