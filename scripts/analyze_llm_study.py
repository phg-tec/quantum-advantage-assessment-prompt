#!/usr/bin/env python3
"""Analyse the LLM assessment study (llm_study/) once its sessions have run.

audit  Agreement of the prompt with the manual audit (Cases sheet of audit_register.xlsx) on
       the 100 audited records: verdict agreement and Cohen's kappa (seven verdicts and four coarse
       classes), the confusion matrix, and agreement on the negative tier, the
       advantage type and the limiting mechanism where both assign one.
zoo    Verdict distribution over the Quantum Algorithm Zoo entries, cross-tabulated
       against the catalogue's speedup labels, with the identified headline
       algorithms. If llm_study/zoo/overlap.csv exists (columns id, audited_case),
       the Zoo verdicts are also compared with those audited records.
Both   Check that every result comes from one prompt version, model and effort.
development
       Overlap between the development inputs (llm_study/prompt_history) and the
       study inputs, matched by the identity of the assessed algorithm, not by
       row identifier: the development identifiers of the Zoo come from an
       earlier version of the catalogue page. See development() for the rules.

Usage: python3 scripts/analyze_llm_study.py [--prompt-sha PREFIX]
Writes llm_study/analysis/*.csv and analysis.json, and prints a summary. Inside the article's
repository it also writes the LaTeX counts and tables used by the article and the supplement.
"""
import argparse
import collections
import csv
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STUDY = ROOT / 'llm_study'
OUT = STUDY / 'analysis'
WORKBOOK = ROOT / 'audit_register.xlsx'
VERDICTS = ['Established advantage', 'Advantage over best-known classical methods', 'Conditional advantage',
            'Advantage under a named hypothesis', 'No claimed advantage within scope', 'Indeterminate',
            'Outside comparison scope']
SHORT = dict(zip(VERDICTS, ['Established', 'Best-known', 'Conditional', 'Named', 'Negative',
                            'Indeterminate', 'Outside']))
COARSE = {v: 'Favourable' for v in VERDICTS[:4]} | {VERDICTS[4]: 'Negative', VERDICTS[5]: 'Indeterminate',
                                                    VERDICTS[6]: 'Outside'}


def read_csv(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_csv(path, rows):
    if not rows:
        return
    keys = list(dict.fromkeys(k for r in rows for k in r))
    with path.open('w', encoding='utf-8', newline='') as f:
        w = csv.DictWriter(f, fieldnames=keys)
        w.writeheader()
        w.writerows(rows)


def register():
    """The manual audit: Cases sheet of audit_register.xlsx."""
    sys.path.insert(0, str(ROOT / 'scripts'))
    from generador import sheet_rows
    return {r['Case ID']: r for r in sheet_rows(WORKBOOK, 'Cases')}


def kappa(pairs, labels):
    """Cohen's kappa for two raters over the given labels."""
    n = len(pairs)
    if not n:
        return None
    po = sum(a == b for a, b in pairs) / n
    ca, cb = collections.Counter(a for a, _ in pairs), collections.Counter(b for _, b in pairs)
    pe = sum(ca[l] * cb[l] for l in labels) / n ** 2
    return None if pe == 1 else (po - pe) / (1 - pe)


def runs(folder):
    """Latest successful manifest line per id, and the results that exist."""
    manifest = {}
    path = folder / 'manifest.csv'
    if path.exists():
        for m in read_csv(path):
            if m['status'] == 'ok':
                manifest[m['id']] = m
    results = {p.stem: json.loads(p.read_text()) for p in folder.glob('*.json') if not p.stem.endswith('.raw')}
    return manifest, results


def provenance(name, rows, manifest, results, prompt_sha):
    missing = [r['id'] for r in rows if r['id'] not in results]
    used = [manifest[r['id']] for r in rows if r['id'] in manifest]
    versions = collections.Counter((m['prompt_sha256'][:12], m['model'], m['effort']) for m in used)
    ok = not missing and len(versions) == 1 and (not prompt_sha or next(iter(versions))[0].startswith(prompt_sha))
    return {'set': name, 'sessions': len(rows), 'completed': len(rows) - len(missing), 'missing': missing,
            'prompt/model/effort': {' / '.join(k): v for k, v in versions.items()}, 'single_version': ok,
            'claude_code_versions': sorted({m['claude_code_version'] for m in used}),
            'output_tokens': sum(int(m['output_tokens'] or 0) for m in used)}


def audit(prompt_sha):
    folder = STUDY / 'audit/results'
    rows = read_csv(STUDY / 'audit/entries.csv')
    manifest, results = runs(folder)
    reg = register()
    pairs = []
    for row in rows:
        cases = (results.get(row['id']) or {}).get('cases') or []
        for i, case_id in enumerate(row['audited_case'].split(';')):
            audited = reg[case_id]
            rec = cases[i]['record'] if i < len(cases) else {}
            pairs.append({'Session': row['id'], 'Case ID': case_id, 'Record class': audited['Record class'],
                          'Algorithm': audited['Algorithm'],
                          'Audit verdict': audited['Verdict'], 'Prompt verdict': rec.get('Verdict', 'Not returned'),
                          'Audit tier': audited['Negative tier'], 'Prompt tier': rec.get('Negative tier', ''),
                          'Audit type': audited['Advantage type'], 'Prompt type': rec.get('Advantage type', ''),
                          'Audit mechanism': audited['Limiting mechanism'],
                          'Prompt mechanism': rec.get('Limiting mechanism', ''),
                          'Prompt contract origin': rec.get('Contract origin', ''),
                          'Verdict agrees': rec.get('Verdict') == audited['Verdict']})
    done = [p for p in pairs if p['Prompt verdict'] in VERDICTS]
    fine = [(p['Audit verdict'], p['Prompt verdict']) for p in done]
    coarse = [(COARSE[a], COARSE[b]) for a, b in fine]
    both_neg = [p for p in done if p['Audit verdict'] == p['Prompt verdict'] == VERDICTS[4]]
    both_pos = [p for p in done if p['Audit verdict'] == p['Prompt verdict'] and p['Audit verdict'] in VERDICTS[:4]]
    both_lim = [p for p in done if p['Audit verdict'] == p['Prompt verdict'] == VERDICTS[4]]
    by_class = {}
    for cls in ('Documented', 'Controlled variant'):
        sub = [p for p in done if p['Record class'] == cls]
        by_class[cls] = {'records': len(sub), 'agree': sum(p['Verdict agrees'] for p in sub)}
    confusion = [{'Audit \\ Prompt': SHORT[a], **{SHORT[b]: sum(x == (a, b) for x in fine) for b in VERDICTS}}
                 for a in VERDICTS]
    summary = {
        'records': len(pairs), 'assessed': len(done),
        'verdict_agreement': sum(a == b for a, b in fine), 'verdict_kappa': kappa(fine, VERDICTS),
        'coarse_agreement': sum(a == b for a, b in coarse),
        'coarse_kappa': kappa(coarse, sorted(set(COARSE.values()))),
        'by_record_class': by_class,
        'tier_agreement_when_both_negative': [sum(p['Audit tier'] == p['Prompt tier'] for p in both_neg), len(both_neg)],
        'type_agreement_when_both_same_positive': [sum(p['Audit type'] == p['Prompt type'] for p in both_pos), len(both_pos)],
        'mechanism_agreement_when_both_negative': [sum(p['Audit mechanism'] == p['Prompt mechanism'] for p in both_lim), len(both_lim)],
        'provenance': provenance('audit', rows, manifest, results, prompt_sha)}
    write_csv(OUT / 'audit_pairs.csv', pairs)
    write_csv(OUT / 'audit_confusion.csv', confusion)
    return summary


def zoo(prompt_sha):
    folder = STUDY / 'zoo/results'
    rows = read_csv(STUDY / 'zoo/entries.csv')
    manifest, results = runs(folder)
    overlap_path = STUDY / 'zoo/overlap.csv'
    overlap = {r['id']: r['audited_case'] for r in read_csv(overlap_path)} if overlap_path.exists() else {}
    reg = register()
    records = []
    for row in rows:
        cases = (results.get(row['id']) or {}).get('cases') or []
        rec = cases[0]['record'] if cases else {}
        audited = overlap.get(row['id'], '')
        entry = row['nominal_claim'].split('"')[1]
        records.append({'id': row['id'], 'Zoo entry': entry, 'Zoo label': row['nominal_label'],
                        'Identified algorithm': rec.get('Algorithm', ''),
                        'Verdict': rec.get('Verdict', 'Not returned'), 'Negative tier': rec.get('Negative tier', ''),
                        'Advantage type': rec.get('Advantage type', ''),
                        'Query-model type': rec.get('Query-model speedup type', ''),
                        'Limiting mechanism': rec.get('Limiting mechanism', ''),
                        'Nominal-claim discrepancy': rec.get('Nominal-claim discrepancy', ''),
                        'Audited case': audited,
                        'Audit verdict': reg[audited]['Verdict'] if audited in reg else ''})
    labels = sorted({r['Zoo label'] for r in records})
    crosstab = [{'Zoo label': l, **{SHORT[v]: sum(r['Zoo label'] == l and r['Verdict'] == v for r in records)
                                    for v in VERDICTS}} for l in labels]
    compared = [r for r in records if r['Audit verdict'] and r['Verdict'] in VERDICTS]
    summary = {'entries': len(rows),
               'verdicts': {SHORT[v]: sum(r['Verdict'] == v for r in records) for v in VERDICTS},
               'favourable': sum(r['Verdict'] in VERDICTS[:4] for r in records),
               'audited_overlaps': len(compared),
               'overlap_agreement': sum(r['Verdict'] == r['Audit verdict'] for r in compared),
               'provenance': provenance('zoo', rows, manifest, results, prompt_sha)}
    write_csv(OUT / 'zoo_records.csv', records)
    write_csv(OUT / 'zoo_label_by_verdict.csv', crosstab)
    return summary


HISTORY = STUDY / 'prompt_history'
IDENTIFIER = re.compile(r'(\d{4}\.\d{4,5})|((?:quant-ph|cs|math)[./]\d{7})|(10\.\d{4,9}/[^\s,;)\]]+)', re.I)
# Capitalised words that are not author surnames (method, object or venue names).
NOT_SURNAME = set('''Quantum Algorithm Algorithms Theorem Section Lemma Corollary Proposition Problem Problems Phys Rev
Lett Science Nature Comput Journal Annual Symposium Proceedings Applied Also With Using Version Abelian Fourier
Hamiltonian Szegedy Johnson Gibbs Monte Carlo Hadamard Boolean Markov Schur Jones Turaev Viro Heegaard Pell
Gauss Legendre Born Oppenheimer BosonSampling Chern Simons Lasso Betti Vietoris Rips Dirac Feynman Laplacian
Schöning Borůvka Kuperberg Zeno Loschmidt Haar SIAM STOC FOCS SODA ICALP CRYPTO EUROCRYPT ASIACRYPT PQCrypto LIPIcs
LNCS ACM IEEE QIC SIGACT News Math Mathematics Information Computation Complexity Chapter Part Paper Model Random
Classical Shortest Lattice Vector Field Theory Ground States Thermal Estimation Phase Sampling Learning Machine
Search Walk Walks Graph Matrix Group Order State Main Appendix Table Equation Step Steps Note Zoo Entry'''.split())


def identifiers(text):
    return {(a or b or c).rstrip('.').lower() for a, b, c in IDENTIFIER.findall(text)}


def surnames(text):
    words = re.findall(r"\b([A-ZÀ-Ý][a-zà-ÿ'’\-]{2,}(?:-[A-Z][a-zà-ÿ]+)?)", text)
    return {w for w in (re.sub(r"['’]s$", '', w) for w in words) if w not in NOT_SURNAME}


def development(zoo_summary):
    """Overlap between development inputs and study inputs, by identity of the assessed algorithm.

    Audit: a development row is the study row with the same algorithm and source fields; the
    development rows requested no variants, so the controlled variants (further contracts of the
    same algorithms) were not development inputs.
    Zoo: development entries come from an earlier version of the catalogue page, so identifiers do
    not correspond. A study entry and a development entry assess the same algorithm when
    (a) they have the same entry name and their headline algorithms share an arXiv or DOI identifier
    or an author surname, unless llm_study/prompt_history/zoo_development_decisions.csv decides
    otherwise, or (b) that file says so. Rule (a) only proposes a match: every automatic match was
    checked by reading both descriptions, and the file overrides the one that was wrong.
    Every pair that (a) cannot confirm, and every development entry that shares an identifier or two
    surnames with an otherwise unmatched study entry, must be decided in that file. A study entry
    whose headline algorithm is paired in zoo/overlap.csv with a Documented audited record whose row
    was a development input counts as assessed in development through that record.
    """
    study_audit = read_csv(STUDY / 'audit/entries.csv')
    dev_audit = read_csv(HISTORY / 'audit_development_entries.csv')
    by_key = {(r['algorithm'], r['sources']): r['id'] for r in study_audit}
    audit_map = {d['development_id']: by_key.get((d['algorithm'], d['sources']), '') for d in dev_audit}
    if '' in audit_map.values() or len(set(audit_map.values())) != len(audit_map):
        sys.exit('development: an audit development row does not match exactly one study row')
    dev_variants = sum(bool(d['variants']) for d in dev_audit)
    study_variants = sum(len(r['audited_case'].split(';')) - 1 for r in study_audit)
    dev_rows_used = set(audit_map.values())

    dev_zoo = read_csv(HISTORY / 'zoo_development_entries.csv')
    decisions = {(d['study_id'], d['development_id']): d for d in read_csv(HISTORY / 'zoo_development_decisions.csv')}
    used_decisions = set()
    study_zoo = read_csv(STUDY / 'zoo/entries.csv')
    found = {r['id']: r for r in read_csv(OUT / 'zoo_records.csv')}
    flags = {r['id']: r['Flags'] for r in read_csv(STUDY / 'zoo/results/summary.csv') if r['Case ID'].endswith('-1')}
    overlap = {r['id']: r['audited_case'] for r in read_csv(STUDY / 'zoo/overlap.csv')}
    reg = register()
    audit_row_of_case = {c: r['id'] for r in study_audit for c in r['audited_case'].split(';')}
    by_name = {d['zoo_entry']: d for d in dev_zoo}

    def decide(sid, did, automatic):
        if (sid, did) in decisions:
            used_decisions.add((sid, did))
            return decisions[(sid, did)]['same_algorithm'] == 'yes', 'manual'
        return automatic

    out, unresolved = [], []
    for row in study_zoo:
        sid, alg = row['id'], found[row['id']]['Identified algorithm']
        name = found[sid]['Zoo entry']
        same_name = by_name.get(name)
        status, dev_id, basis = 'Not used in development', '', ''
        if same_name:
            shared = identifiers(alg) & identifiers(same_name['headline_algorithm'])
            common = surnames(alg) & surnames(same_name['headline_algorithm'])
            auto = (True, 'identifier') if shared else (True, 'author') if common else (None, '')
            same, basis = decide(sid, same_name['development_id'], auto)
            if same is None:
                unresolved.append((sid, same_name['development_id']))
            elif same:
                status, dev_id = 'Same entry and algorithm', same_name['development_id']
        if not dev_id:
            for d in dev_zoo:
                if d is same_name:
                    continue
                if not (identifiers(alg) & identifiers(d['headline_algorithm'])
                        or len(surnames(alg) & surnames(d['headline_algorithm'])) >= 2):
                    continue
                same, b = decide(sid, d['development_id'], (None, ''))
                if same is None:
                    unresolved.append((sid, d['development_id']))
                elif same and not dev_id:
                    status, dev_id, basis = 'Algorithm of another development entry', d['development_id'], b
        if not dev_id and same_name:
            status = 'Same entry, headline algorithm not assessed in development'
        case = overlap.get(sid, '')
        if not dev_id and case and reg[case]['Record class'] == 'Documented' and audit_row_of_case[case] in dev_rows_used:
            status, dev_id, basis = 'Algorithm of an audited record used in development', audit_row_of_case[case], 'overlap'
        out.append({'id': sid, 'Zoo entry': name, 'Same-name development entry': same_name['development_id'] if same_name else '',
                    'Status': status, 'Matched development input': dev_id, 'Basis': basis,
                    'Verdict': found[sid]['Verdict'], 'Flags': flags.get(sid, '')})
    if unresolved:
        sys.exit(f'development: undecided algorithm pairs {unresolved}; add them to zoo_development_decisions.csv')
    if set(decisions) - used_decisions:
        sys.exit(f'development: decisions for pairs that are not candidates {sorted(set(decisions) - used_decisions)}')
    write_csv(OUT / 'zoo_development.csv', out)
    status = collections.Counter(r['Status'] for r in out)
    unseen = [r for r in out if r['Status'] == 'Not used in development']
    used = [r for r in out if r['Matched development input']]
    sessions = read_csv(HISTORY / 'development_sessions.csv')
    return {'sessions': len(sessions), 'versions': len(read_csv(HISTORY / 'versions.csv')),
            'audit_rows': len(dev_audit), 'audit_rows_matched': len(dev_rows_used),
            'audit_rows_same_number': sum(d[1:] == s[1:] for d, s in audit_map.items()),
            'audit_variants_in_development': dev_variants, 'audit_variants_in_study': study_variants,
            'zoo_entries': len(dev_zoo), 'zoo_same_name': sum(bool(r['Same-name development entry']) for r in out),
            'zoo_status': dict(status), 'zoo_algorithm_used': len(used),
            'zoo_manual_decisions': len(decisions),
            'unseen': [r['id'] for r in unseen],
            'unseen_verdicts': {SHORT[v]: sum(r['Verdict'] == v for r in unseen) for v in VERDICTS},
            'unseen_flagged': sum(bool(r['Flags']) for r in unseen)}


def write_macros(result):
    """LaTeX macros for the article and the supplement, so that their numbers come from this analysis."""
    a, z = result['audit'], result['zoo']
    manifests = [m for s in ('zoo', 'audit') for m in read_csv(STUDY / s / 'results/manifest.csv') if m['status'] == 'ok']
    k = lambda x: f'{x:.2f}'
    macros = {'PromptSha': next(iter(a['provenance']['prompt/model/effort'])).split(' / ')[0],
              'Sessions': len(manifests), 'OutputMTokens': f"{sum(int(m['output_tokens']) for m in manifests) / 1e6:.1f}",
              'MeanMinutes': f"{sum(float(m['duration_s']) for m in manifests) / len(manifests) / 60:.0f}",
              'ZooEntries': z['entries'], 'ZooFavourable': z['favourable'],
              **{'Zoo' + s.replace('-', ''): n for s, n in z['verdicts'].items()},
              'ZooOverlap': z['audited_overlaps'], 'ZooOverlapAgree': z['overlap_agreement'],
              'AuditSessions': a['provenance']['sessions'], 'AuditRecords': a['records'],
              'Agree': a['verdict_agreement'], 'Kappa': k(a['verdict_kappa']),
              'CoarseAgree': a['coarse_agreement'], 'CoarseKappa': k(a['coarse_kappa']),
              'DocAgree': a['by_record_class']['Documented']['agree'], 'DocRecords': a['by_record_class']['Documented']['records'],
              'VarAgree': a['by_record_class']['Controlled variant']['agree'],
              'VarRecords': a['by_record_class']['Controlled variant']['records'],
              'TierAgree': a['tier_agreement_when_both_negative'][0], 'BothNegative': a['tier_agreement_when_both_negative'][1],
              'MechAgree': a['mechanism_agreement_when_both_negative'][0],
              'TypeAgree': a['type_agreement_when_both_same_positive'][0],
              'BothPositive': a['type_agreement_when_both_same_positive'][1],
              'Disagreements': a['assessed'] - a['verdict_agreement']}
    d = result['development']
    macros |= {'DevSessions': d['sessions'], 'DevAuditRows': d['audit_rows'], 'DevZooEntries': d['zoo_entries'],
               'DevZooSameName': d['zoo_same_name'], 'DevZooNewName': z['entries'] - d['zoo_same_name'],
               'DevZooAlgSameEntry': d['zoo_status'].get('Same entry and algorithm', 0),
               'DevZooAlgOtherEntry': d['zoo_status'].get('Algorithm of another development entry', 0),
               'DevZooAlgAudit': d['zoo_status'].get('Algorithm of an audited record used in development', 0),
               'DevZooAlgUsed': d['zoo_algorithm_used'], 'DevZooUnseen': len(d['unseen']),
               'DevZooEntryOnly': d['zoo_status'].get('Same entry, headline algorithm not assessed in development', 0),
               **{'DevUnseen' + s.replace('-', ''): n for s, n in d['unseen_verdicts'].items()},
               'DevUnseenFlagged': d['unseen_flagged']}
    for row in read_csv(OUT / 'zoo_label_by_verdict.csv'):
        label = 'ZooLabel' + re.sub(r'[^A-Za-z]', '', row['Zoo label'].title())
        macros[label] = sum(int(row[SHORT[v]]) for v in VERDICTS)
        macros |= {label + SHORT[v].replace('-', ''): int(row[SHORT[v]]) for v in VERDICTS}
    text = '% Generated by scripts/analyze_llm_study.py from llm_study/analysis/analysis.json; do not edit.\n'
    text += ''.join(f'\\newcommand{{\\LLM{name}}}{{{value}}}\n' for name, value in macros.items())
    for path in (ROOT / 'generated/llm_counts.tex', ROOT / 'supplementary/generated/llm_counts.tex'):
        if path.parent.is_dir():  # LaTeX outputs only inside the article's repository
            path.write_text(text)


def write_tables():
    """LaTeX tables: verdict distributions (article), Zoo labels and confusion matrix (supplement)."""
    if not (ROOT / 'generated').is_dir() or not (ROOT / 'supplementary/generated').is_dir():
        return  # outside the article's repository only the CSV and JSON analysis is written
    pairs = read_csv(OUT / 'audit_pairs.csv')
    zoo_rows = read_csv(OUT / 'zoo_records.csv')
    short = dict(SHORT, **{VERDICTS[3]: 'Named hypothesis', VERDICTS[4]: 'No claimed advantage'})
    count = lambda rows, key: [sum(r[key] == v for r in rows) for v in VERDICTS]
    zoo_n, reg_n, llm_n = count(zoo_rows, 'Verdict'), count(pairs, 'Audit verdict'), count(pairs, 'Prompt verdict')
    main = [r'\begin{table}[!t]\centering\caption{Verdicts of the assessment prompt on the Quantum Algorithm Zoo and on the audited records, with the manual audit.}\label{tab:llm-verdicts}',
            r'\footnotesize\begin{tabular}{@{}lrrr@{}}\toprule',
            r'& Zoo & \multicolumn{2}{c}{Audited records}\\\cmidrule(l){3-4}',
            r'Verdict & prompt & audit & prompt\\\midrule']
    main += [f'{short[v]} & {a} & {b} & {c}\\\\' for v, a, b, c in zip(VERDICTS, zoo_n, reg_n, llm_n)]
    main += [f'\\midrule Total & {sum(zoo_n)} & {sum(reg_n)} & {sum(llm_n)}\\\\',
             r'\bottomrule\end{tabular}\end{table}']
    (ROOT / 'generated/llm_table.tex').write_text('\n'.join(main) + '\n')
    head = ' & '.join(SHORT[v] for v in VERDICTS)
    sup = [r'\begin{table}[htbp]\centering\small\caption{Zoo speedup labels against the prompt verdicts.}\label{tab:sup-llm-zoo}',
           r'\resizebox{\textwidth}{!}{\begin{tabular}{@{}l' + 'r' * 8 + r'@{}}\toprule Zoo label & ' + head + r' & Total\\\midrule']
    for row in read_csv(OUT / 'zoo_label_by_verdict.csv'):
        values = [int(row[SHORT[v]]) for v in VERDICTS]
        sup.append(row['Zoo label'] + ' & ' + ' & '.join(map(str, values)) + f' & {sum(values)}\\\\')
    sup += [r'\bottomrule\end{tabular}}\end{table}',
            r'\begin{table}[htbp]\centering\small\caption{Audit verdicts (rows) against prompt verdicts (columns) on the 100 audited records.}\label{tab:sup-llm-confusion}',
            r'\resizebox{\textwidth}{!}{\begin{tabular}{@{}l' + 'r' * 7 + r'@{}}\toprule Audit \textbackslash{} prompt & ' + head + r'\\\midrule']
    for row in read_csv(OUT / 'audit_confusion.csv'):
        sup.append(row['Audit \\ Prompt'] + ' & ' + ' & '.join(row[SHORT[v]] for v in VERDICTS) + r'\\')
    sup.append(r'\bottomrule\end{tabular}}\end{table}')
    sup += [r'\begingroup\small\begin{longtable}{@{}lll@{}}',
            r'\caption{Records on which the prompt verdict differs from the authors\' audit; the reasons are discussed below.}\label{tab:sup-llm-disagreements}\\',
            r'\toprule Case & Audit & Prompt\\\midrule\endfirsthead',
            r'\toprule Case & Audit & Prompt\\\midrule\endhead', r'\bottomrule\endfoot']
    for p in pairs:
        if p['Verdict agrees'] != 'True':
            c = p['Case ID']
            sup.append(f"\\hyperref[case:{c}]{{{c}}} & {SHORT[p['Audit verdict']]} & {SHORT[p['Prompt verdict']]}\\\\")
    sup.append(r'\end{longtable}\endgroup')
    (ROOT / 'supplementary/generated/llm_tables.tex').write_text('\n'.join(sup) + '\n')


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n\n')[0])
    ap.add_argument('--prompt-sha', default='', help='expected prompt sha256 prefix of every run')
    args = ap.parse_args()
    OUT.mkdir(parents=True, exist_ok=True)
    result = {'audit': audit(args.prompt_sha), 'zoo': zoo(args.prompt_sha)}
    result['development'] = development(result['zoo'])
    (OUT / 'analysis.json').write_text(json.dumps(result, indent=1, ensure_ascii=False))
    write_macros(result)
    write_tables()
    print(json.dumps(result, indent=1, ensure_ascii=False))


if __name__ == '__main__':
    main()
