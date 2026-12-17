#!/usr/bin/env python3
"""Run the LLM quantum-advantage assessment over a list of algorithms.

Each row of the input CSV is assessed separately, in its own non-interactive
Claude Code session (`claude -p`). The session receives
supplementary/llm_assessment_prompt.txt as its system prompt, the row as its
INPUT, and scripts/llm_assessment_schema.json as the required output format.
It uses the Claude Code login of the person running it (no API key needed).
When the sessions finish, the records are checked against the labels and
consistency rules of the prompt and shown as a table.

Usage:
  python3 scripts/run_llm_assessment.py llm_study/zoo/entries.csv
  python3 scripts/run_llm_assessment.py entries.csv --ids Z01,Z03 --parallel 2
  python3 scripts/run_llm_assessment.py entries.csv --summary      # table only, no runs

Input CSV, one row per algorithm (only id and algorithm are required):
  id             short identifier, e.g. Z01; records are numbered Z01-1, Z01-2, ...
  algorithm      INPUT field 1: name, version and defining paper (DOI or arXiv)
  sources        references to consult, separated by ';' (DOI, arXiv id, URL or local PDF path)
  task_output, input_access, guarantees, comparator, claim
                 INPUT fields 2-6; empty means "derive from the cited sources"
  nominal_claim  INPUT field 7: speedup stated by the source or catalogue
  nominal_label  that speedup type as one word, for the table (e.g. Polynomial)
  variants       INPUT field 8: contract variants to assess; empty means none
  audited_case   optional Case ID(s) of human-audited records to compare with,
                 separated by ";" in the order of the requested records

Output (default: <csv folder>/results/):
  <id>.json      the session's structured output (written assessment and records)
  <id>.raw.json  the full CLI result (model, usage, session id)
  manifest.csv   one line per run: time, model, effort, CLI version, input hashes, tokens
  summary.csv    one line per record, with the validation flags
A row whose <id>.json already exists is skipped, so an interrupted batch can be
relaunched; use --force to rerun it. With --stop-on-error no further session
starts after one fails.
"""
import argparse
import csv
import hashlib
import json
import shutil
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PROMPT = ROOT / 'supplementary/llm_assessment_prompt.txt'
SCHEMA = ROOT / 'scripts/llm_assessment_schema.json'
AUDIT = ROOT / 'supplementary/data/audit_cases_en.csv'

MODEL, EFFORT = 'claude-opus-5-5', 'high'
TOOLS = 'WebSearch,WebFetch'
TIMEOUT_S = 3600

# INPUT fields of the prompt: (CSV column, heading, value when the column is empty).
INPUT_FIELDS = [
    ('algorithm', '1. Quantum algorithm', None),
    ('task_output', '2. Task and output', 'derive from the cited sources'),
    ('input_access', '3. Input and access', 'derive from the cited sources'),
    ('guarantees', '4. Guarantees and regime', 'derive from the cited sources'),
    ('comparator', '5. Classical comparator and scope',
     'identify the best documented classical method for this contract'),
    ('claim', '6. Claim to be assessed', 'derive from the cited sources'),
    ('nominal_claim', '7. Nominal claim in the literature', 'not specified'),
    ('variants', '8. Contract variants to assess', 'none'),
]
RUN_NOTE = """Run conditions: this is a non-interactive run, so you cannot ask questions; derive missing inputs from the sources or record them in "missing_data". Return the result only through the structured output: "written_assessment" holds OUTPUT part 1, and "cases" and "candidate_variants" hold the JSON object of OUTPUT part 2 (no code block is needed). Number the records {id}-1, {id}-2, ... in "Case ID". Consult the primary sources with web search and fetch, and distinguish sources you consulted from sources you only saw cited."""

# Labels of the prompt (steps 6-8), used by the checks.
VERDICTS = ['Established advantage', 'Advantage over best-known classical methods',
            'Conditional advantage', 'Advantage under a named hypothesis',
            'No claimed advantage within scope', 'Indeterminate', 'Outside comparison scope']
POSITIVE, NEGATIVE = set(VERDICTS[:4]), VERDICTS[4]
TYPES = {'Bounded', 'Subpolynomial', 'Polynomial', 'Superpolynomial', 'Not determined'}
CONTRACT_FIELDS = {'Input', 'Output', 'Accuracy', 'Reliability', 'Instances', 'Workload', 'Resource'}

SHORT = {'Established advantage': 'Established', 'Advantage over best-known classical methods': 'Best-known',
         'Conditional advantage': 'Conditional', 'Advantage under a named hypothesis': 'Named hypothesis',
         'No claimed advantage within scope': 'No advantage', 'Indeterminate': 'Indeterminate',
         'Outside comparison scope': 'Outside scope',
         'Shared-interface bottleneck': 'Shared interface', 'Route-specific interface bottleneck': 'Route interface',
         'Quantum overhead': 'Overhead', 'Unfavorable scaling': 'Scaling', 'Classical competition': 'Classical comp.',
         'Shared by both procedures': 'shared', 'Specific to the quantum route': 'quantum-specific',
         'Not applicable': '-', 'Not determined': 'n.d.'}
COLOR = {'Established': '32', 'Best-known': '36', 'Conditional': '34', 'Named hypothesis': '35',
         'No advantage': '31', 'Indeterminate': '33', 'Outside scope': '90'}


def sha256(text):
    return hashlib.sha256(text.encode()).hexdigest()


def build_input(row):
    lines = ['INPUT']
    for col, heading, default in INPUT_FIELDS:
        lines.append(f'{heading}: {(row.get(col) or "").strip() or default}')
    if (row.get('sources') or '').strip():
        lines.append('Sources: ' + '; '.join(s.strip() for s in row['sources'].split(';') if s.strip()))
    return '\n'.join(lines) + '\n\n' + RUN_NOTE.format(id=row['id'])


def run_one(row, out, args, cli_version):
    """Assess one row in its own claude -p session; write its files and return a manifest line."""
    message = build_input(row)
    cmd = ['claude', '-p', message, '--model', args.model, '--effort', args.effort,
           '--system-prompt-file', str(PROMPT), '--json-schema', SCHEMA.read_text(),
           '--output-format', 'json', '--tools', TOOLS, '--allowedTools', TOOLS,
           '--permission-mode', 'dontAsk', '--strict-mcp-config', '--setting-sources', '',
           '--no-session-persistence']
    started, t0 = datetime.now(timezone.utc).isoformat(timespec='seconds'), time.time()
    status, env = 'ok', {}
    with tempfile.TemporaryDirectory() as cwd:  # empty folder: no project files or CLAUDE.md
        try:
            proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=args.timeout)
            env = json.loads(proc.stdout) if proc.stdout.strip() else {}
            if proc.returncode or env.get('is_error') or not env.get('structured_output'):
                status = f"error: {env.get('subtype') or proc.stderr.strip()[:200] or proc.returncode}"
        except subprocess.TimeoutExpired:
            status = 'error: timeout'
        except json.JSONDecodeError:
            status = 'error: unreadable CLI output'
    rid = row['id']
    (out / f'{rid}.raw.json').write_text(json.dumps(env, indent=1, ensure_ascii=False))
    if status == 'ok':
        (out / f'{rid}.json').write_text(json.dumps(env['structured_output'], indent=1, ensure_ascii=False))
    usage = env.get('usage') or {}
    return {'id': rid, 'started_utc': started, 'duration_s': round(time.time() - t0), 'status': status,
            'model': ','.join(env.get('modelUsage') or [args.model]), 'effort': args.effort,
            'claude_code_version': cli_version, 'prompt_sha256': sha256(PROMPT.read_text()),
            'schema_sha256': sha256(SCHEMA.read_text()), 'input_sha256': sha256(message),
            'input_tokens': usage.get('input_tokens'), 'cache_read_tokens': usage.get('cache_read_input_tokens'),
            'cache_creation_tokens': usage.get('cache_creation_input_tokens'),
            'output_tokens': usage.get('output_tokens'),
            'web_searches': (usage.get('server_tool_use') or {}).get('web_search_requests'),
            'turns': env.get('num_turns'), 'session_id': env.get('session_id'),
            'list_price_usd': env.get('total_cost_usd')}


def check(case, rid, first):
    """Validation flags for one record: labels, verdict consistency, variant and diagnosis rules."""
    rec, var, diag = case.get('record', {}), case.get('variant') or {}, case.get('diagnosis') or {}
    flags = []
    v, tier, adv = rec.get('Verdict'), rec.get('Negative tier'), rec.get('Advantage type')
    if (v == NEGATIVE) != (tier != 'Not applicable'):
        flags.append('tier vs verdict')
    if v in POSITIVE and adv not in TYPES:
        flags.append('advantage verdict without type')
    if v not in POSITIVE and adv != 'Not applicable':
        flags.append('type without advantage verdict')
    if not str(rec.get('Case ID', '')).startswith(f'{rid}-'):
        flags.append('case id')
    if not case.get('sources'):
        flags.append('no sources')
    changed, cls, origin = set(var.get('changed_fields') or []), rec.get('Record class'), rec.get('Contract origin')
    if first and (var.get('variant_of') or changed or cls != 'Documented'):
        flags.append('record 1 is not the source contract')
    if not first:
        if not var.get('variant_of') or not changed or cls != 'Controlled variant':
            flags.append('undeclared variant')
        expected = ('Constructed access/output/parameter variant' if changed & CONTRACT_FIELDS
                    else 'Source-based implementation/comparator assessment')
        if origin != expected:
            flags.append('contract origin vs changed fields')
    mech, shared = rec.get('Limiting mechanism'), diag.get('limiting_cost_shared')
    if v in POSITIVE and mech != 'None':
        flags.append('mechanism on supported advantage')
    if v == 'Advantage under a named hypothesis' and {rec.get('Query-model speedup type'),
                                                      rec.get('End-to-end speedup type')} != {'Not determined'}:
        flags.append('certified type under named hypothesis')
    if mech == 'Shared-interface bottleneck' and shared != 'Shared by both procedures':
        flags.append('shared mechanism, cost not shared')
    if mech == 'Route-specific interface bottleneck' and shared != 'Specific to the quantum route':
        flags.append('route mechanism, cost not quantum-specific')
    if v in POSITIVE | {NEGATIVE} and not diag.get('dominant_component'):
        flags.append('no dominant component')
    return flags


def collect(rows, out):
    audit = {}
    if AUDIT.exists():
        with AUDIT.open(encoding='utf-8-sig', newline='') as f:
            audit = {r['Case ID']: r['Verdict'] for r in csv.DictReader(f)}
    records, candidates = [], []
    for row in rows:
        rid, path = row['id'], out / f"{row['id']}.json"
        if not path.exists():
            records.append({'id': rid, 'Case ID': rid, 'Flags': 'not run or failed'})
            continue
        data = json.loads(path.read_text())
        for c in data.get('candidate_variants') or []:
            candidates.append({'id': rid, **c})
        for i, case in enumerate(data.get('cases') or []):
            rec, var, diag = case.get('record', {}), case.get('variant') or {}, case.get('diagnosis') or {}
            listed = [c.strip() for c in (row.get('audited_case') or '').split(';')]
            audited = listed[i] if i < len(listed) else ''
            records.append({
                'id': rid, 'Case ID': rec.get('Case ID'), 'Algorithm': rec.get('Algorithm'),
                'Nominal': row.get('nominal_label', ''), 'Variant of': var.get('variant_of'),
                'Changed fields': ', '.join(var.get('changed_fields') or []),
                'Verdict': rec.get('Verdict'), 'Negative tier': rec.get('Negative tier'),
                'Advantage type': rec.get('Advantage type'),
                'Query-model type': rec.get('Query-model speedup type'),
                'End-to-end type': rec.get('End-to-end speedup type'),
                'Limiting mechanism': rec.get('Limiting mechanism'),
                'Dominant component': diag.get('dominant_component'),
                'Limiting cost shared': diag.get('limiting_cost_shared'),
                'Discrepancy source': diag.get('nominal_discrepancy_source'),
                'Speedup ceiling': rec.get('Speedup ceiling'),
                'Nominal-claim discrepancy': rec.get('Nominal-claim discrepancy'),
                'Audited case': audited, 'Audited verdict': audit.get(audited, ''),
                'Flags': '; '.join(check(case, rid, first=(i == 0)))})
    for name, items in (('summary.csv', records), ('candidate_variants.csv', candidates)):
        if items:
            keys = list(dict.fromkeys(k for it in items for k in it))
            with (out / name).open('w', encoding='utf-8', newline='') as f:
                w = csv.DictWriter(f, fieldnames=keys)
                w.writeheader()
                w.writerows(items)
    return records, candidates


def show(records, candidates, manifest, out, color):
    def paint(text, width):
        cell = text[:width].ljust(width)
        return f'\033[{COLOR[text]}m{cell}\033[0m' if color and text in COLOR else cell

    def s(value):
        return SHORT.get(value, value or '')

    cols = [('Case', 7), ('Algorithm', 26), ('Nominal', 15), ('Verdict', 16), ('Tier', 18),
            ('Query', 15), ('E2E', 15), ('Mechanism', 16), ('Limiting cost', 16)]
    print('  '.join(name.ljust(w) for name, w in cols) + '  Flags')
    print('-' * (sum(w + 2 for _, w in cols) + 5))
    for r in records:
        case = r['Case ID'] or r['id']
        if r.get('Variant of'):
            case = '└' + case.split('-')[-1]
        cells = [case, r.get('Algorithm') or '', r.get('Nominal') or '', s(r.get('Verdict')),
                 s(r.get('Negative tier')), s(r.get('Query-model type')), s(r.get('End-to-end type')),
                 s(r.get('Limiting mechanism')), s(r.get('Limiting cost shared'))]
        flags = r.get('Flags') or ''
        if r.get('Audited verdict') and r['Audited verdict'] != r.get('Verdict'):
            flags = '; '.join(x for x in (flags, f"audit {r['Audited case']}: {s(r['Audited verdict'])}") if x)
        line = '  '.join(paint(str(c), w) if i == 3 else str(c)[:w].ljust(w)
                         for i, (c, (_, w)) in enumerate(zip(cells, cols)))
        print(line + '  ' + (flags or '-'))
    counts = {}
    for r in records:
        if r.get('Verdict'):
            counts[s(r['Verdict'])] = counts.get(s(r['Verdict']), 0) + 1
    print('\nVerdicts: ' + ' · '.join(f'{n} {k}' for k, n in counts.items()))
    flagged = [r['Case ID'] or r['id'] for r in records if r.get('Flags')]
    if flagged:
        print('Check: ' + ', '.join(flagged))
    if candidates:
        print(f'Candidate variants: {len(candidates)} (see candidate_variants.csv)')
    if manifest:
        tok = lambda k: sum(int(m.get(k) or 0) for m in manifest)
        print(f"Runs: {len(manifest)} · input {tok('input_tokens') + tok('cache_read_tokens') + tok('cache_creation_tokens'):,}"
              f" tokens (cache read {tok('cache_read_tokens'):,}) · output {tok('output_tokens'):,} tokens")
    print(f'Results: {out}')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('csv', type=Path, help='input CSV, one row per algorithm')
    ap.add_argument('--ids', help='comma-separated ids to run (default: all rows)')
    ap.add_argument('--parallel', type=int, default=1, help='sessions running at once (default 1)')
    ap.add_argument('--out', type=Path, help='output folder (default: <csv folder>/results)')
    ap.add_argument('--model', default=MODEL)
    ap.add_argument('--effort', default=EFFORT)
    ap.add_argument('--timeout', type=int, default=TIMEOUT_S, help='seconds per session')
    ap.add_argument('--force', action='store_true', help='rerun rows that already have a result')
    ap.add_argument('--summary', action='store_true', help='do not run; only check and show the results')
    ap.add_argument('--no-color', action='store_true')
    ap.add_argument('--stop-on-error', action='store_true',
                    help='start no further sessions after one fails (e.g. at a usage limit)')
    args = ap.parse_args()

    with args.csv.open(encoding='utf-8-sig', newline='') as f:
        rows = [r for r in csv.DictReader(f) if (r.get('id') or '').strip()]
    if args.ids:
        wanted = {x.strip() for x in args.ids.split(',')}
        rows = [r for r in rows if r['id'] in wanted]
    out = args.out or args.csv.parent / 'results'
    out.mkdir(parents=True, exist_ok=True)

    manifest = []
    todo = [r for r in rows if args.force or not (out / f"{r['id']}.json").exists()]
    if not args.summary and todo:
        if not shutil.which('claude'):
            sys.exit('Claude Code (the claude command) is not installed or not on PATH.')
        cli_version = subprocess.run(['claude', '--version'], capture_output=True, text=True).stdout.strip()
        print(f'{len(todo)} session(s), {args.parallel} at a time · {args.model} ({args.effort}) · '
              f'Claude Code {cli_version} · prompt {sha256(PROMPT.read_text())[:12]}', flush=True)
        with ThreadPoolExecutor(max_workers=max(1, args.parallel)) as pool:
            futures = {pool.submit(run_one, r, out, args, cli_version): r['id'] for r in todo}
            for fut in as_completed(futures):
                m = fut.result()
                manifest.append(m)
                print(f"  {m['id']}: {m['status']} ({m['duration_s']} s)", flush=True)
                if args.stop_on_error and m['status'] != 'ok':
                    for other in futures:
                        other.cancel()
                path = out / 'manifest.csv'
                new = not path.exists()
                with path.open('a', encoding='utf-8', newline='') as f:
                    w = csv.DictWriter(f, fieldnames=list(m))
                    if new:
                        w.writeheader()
                    w.writerow(m)
        print()
    records, candidates = collect(rows, out)
    show(records, candidates, manifest, out, color=sys.stdout.isatty() and not args.no_color)


if __name__ == '__main__':
    main()
