#!/usr/bin/env python3
"""Rebuild the Zoo inputs of the study: llm_study/zoo/snapshot/ and llm_study/zoo/entries.csv.

The text of the Quantum Algorithm Zoo is not redistributed in this repository.
This script downloads the page that the study used from the Internet Archive,
checks that it is byte-identical to the frozen snapshot, and builds the 96 input
rows from it exactly as they were built for the study (the code below is the
Zoo part of the script that produced llm_study/zoo/entries.csv). Both files are
checked against the SHA-256 recorded in llm_study/FROZEN.md and SHA256SUMS.

Usage: python3 scripts/build_zoo_entries.py [--html PATH]
  --html PATH  use a local copy of the page instead of downloading it
"""
import argparse
import csv
import gzip
import hashlib
import html
import re
import sys
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'llm_study'
SNAPSHOT = STUDY / 'zoo/snapshot/quantumalgorithmzoo_2026-12-10.html'
ENTRIES = STUDY / 'zoo/entries.csv'
# Original bytes of the page ("Last updated: December 8, 2026") as archived by the Internet Archive.
ARCHIVE_URL = 'https://web.archive.org/web/20261217104714id_/https://quantumalgorithmzoo.org/'
SNAPSHOT_SHA = '6a513017a2cdac58bd252f762787c0fb980b68f29d1e1a29fafea7585e12c9ea'
ENTRIES_SHA = '138508458f55307e403aebde8157aae1eecdc622db976f038b1ede11e89b8c0f'
FIELDS = ['id', 'algorithm', 'sources', 'nominal_claim', 'nominal_label', 'task_output', 'input_access',
          'guarantees', 'comparator', 'claim', 'variants', 'audited_case']
HEADLINE_RULE = ('the algorithm that carries the entry\'s speedup label; if several do, the first one the '
                 'entry describes. Identify it and its defining paper from the entry and its references, '
                 'and name it in "Algorithm".')


def text(fragment):
    """HTML fragment to plain text: citation links become [n], tags are dropped, spaces collapsed."""
    fragment = re.sub(r'<a href="#[^"]*">(\d+)</a>', r'\1', fragment)
    fragment = re.sub(r'<br\s*/?>', ' ', fragment)
    fragment = re.sub(r'<[^>]+>', '', fragment)
    return re.sub(r'\s+', ' ', html.unescape(fragment)).strip()


def label(speedup):
    s = speedup.lower()
    for key, name in (('superpoly', 'Superpolynomial'), ('exponential', 'Exponential'),
                      ('polynomial', 'Polynomial'), ('constant', 'Constant factor')):
        if s.startswith(key):
            return name
    return 'Other'


def zoo_rows(page):
    body = page[:page.index('id="acknowledgments"')]
    refs = {}
    ref_part = page[page.index('id="references"'):]
    for m in re.finditer(r'<dt id="([^"]+)">\s*(\d+)\s*</dt>\s*<dd>(.*?)</dd>', ref_part, re.S):
        refs[m[1]] = f'[{m[2]}] ' + text(m[3])
    starts = [m.start() for m in re.finditer(r'<b(?: id="[^"]*")?>\s*Algorithm:', body)]
    rows = []
    for k, start in enumerate(starts, 1):
        block = body[start:starts[k] if k < len(starts) else len(body)]
        block = re.split(r'<h2\b', block)[0]
        name = text(re.search(r'Algorithm:\s*(?:</b>)?(.*?)<br', block, re.S)[1])
        speedup = text(re.search(r'Speedup:\s*(?:</b>)?(.*?)<br', block, re.S)[1])
        desc_m = re.search(r'Description:\s*(?:</b>)?(.*)', block, re.S)
        description = text(desc_m[1]) if desc_m else ''
        cited = list(dict.fromkeys(re.findall(r'href="#([^"]+)"', desc_m[1] if desc_m else '')))
        sources = [refs[c] for c in cited if c in refs]
        rows.append({'id': f'Z{k:02d}',
                     'algorithm': f'Headline algorithm of the Quantum Algorithm Zoo entry "{name}": {HEADLINE_RULE}',
                     'sources': '; '.join(re.sub(r'doi:\S+', lambda d: d[0].replace(';', '%3B'), s).replace(';', ',')
                                         for s in sources),
                     'nominal_claim': f'Quantum Algorithm Zoo, entry "{name}", speedup label "{speedup}". '
                                      f'Description: {description}',
                     'nominal_label': label(speedup)})
    return rows


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--html', type=Path, help='local copy of the page instead of downloading it')
    args = ap.parse_args()
    if args.html:
        data = args.html.read_bytes()
    else:
        request = urllib.request.Request(ARCHIVE_URL, headers={'User-Agent': 'build_zoo_entries.py'})
        with urllib.request.urlopen(request, timeout=120) as response:
            data = response.read()
    if data[:2] == b'\x1f\x8b':  # the archive can serve the original bytes gzip-compressed
        data = gzip.decompress(data)
    if hashlib.sha256(data).hexdigest() != SNAPSHOT_SHA:
        sys.exit('The page is not the frozen snapshot of the study (SHA-256 differs).')
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_bytes(data)
    rows = zoo_rows(data.decode('utf-8'))
    with ENTRIES.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=FIELDS)
        w.writeheader()
        w.writerows({k: r.get(k, '') for k in FIELDS} for r in rows)
    if hashlib.sha256(ENTRIES.read_bytes()).hexdigest() != ENTRIES_SHA:
        sys.exit('entries.csv was rebuilt but differs from the frozen input.')
    print(f'{SNAPSHOT.relative_to(ROOT)} and {ENTRIES.relative_to(ROOT)} ({len(rows)} entries) match the frozen hashes.')


if __name__ == '__main__':
    main()
