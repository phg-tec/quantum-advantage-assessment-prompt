# Evolution of the assessment prompt

The prompt was refined progressively, on Quantum Algorithm Zoo entries and on
audited records, to obtain assessments as accurate as possible under the rules
of the article. Each version is identified by the SHA-256 of
`supplementary/llm_assessment_prompt.txt` that every session records in its
manifest line.

- `versions.csv`: the eleven versions in order, with the first and last session
  that used each, the number of sessions, the sets, and the rule that changed.
- `development_sessions.csv`: every development session (195), with its start
  time, prompt, schema and input hashes, model, effort and Claude Code version.

- `audit_development_entries.csv`: the input of every audited row used in
  development (81 rows, identifiers `Fnn`/`Hnn`): algorithm, defining source and
  requested variants, exactly as given to the sessions. No row requested a
  variant, so the controlled variants were not development inputs.
- `zoo_development_entries.csv`: the 85 Zoo entries used in development
  (identifiers `Z01`–`Z85` of an earlier version of the catalogue page, which do
  not correspond to the identifiers of the study snapshot), with the speedup
  label and the headline algorithm identified by the last development session
  of each entry.
- `zoo_development_decisions.csv`: the manual decisions on whether a study entry
  and a development entry assess the same algorithm, with their reasons, for
  the pairs that the automatic rule of `scripts/analyze_llm_study.py` decides
  wrongly or cannot decide.

`bash llm_study/run.sh analyze` matches these inputs with the study inputs by the
identity of the assessed algorithm and writes `analysis/zoo_development.csv`:
an audited development row matches the study row with the same algorithm and
source fields; a Zoo study entry matches a development entry with the same
entry name whose headline algorithm shares a cited arXiv or DOI identifier or an
author surname, unless a decision says otherwise. Every automatic match was
checked against both descriptions; one (Z14) was wrong and is overridden. A Zoo
entry whose headline algorithm is paired in `zoo/overlap.csv` with a documented
audited record counts as assessed in development through that record.

The text of the intermediate versions was not kept; their hashes and the rule
each one changed are recorded here. Version 11 (`88cfb727e515…`) is the frozen
version, in `supplementary/llm_assessment_prompt.txt`.

## How to check that the study ran once with the frozen prompt

1. `sha256sum supplementary/llm_assessment_prompt.txt` gives the hash of
   version 11. `bash llm_study/run.sh` refuses to start with any other text.
2. Every line of `llm_study/zoo/results/manifest.csv` and
   `llm_study/audit/results/manifest.csv` records that hash, the same schema
   hash, model, effort and Claude Code version.
3. The last development session (version 10) started on 2026-12-10 at 10:35 UTC.
   All study sessions started between 14:23 and 21:25 UTC that day, and no
   session with an earlier version started after 10:35.
4. Each study input row has exactly one successful session. The only repeated
   rows are V33 and V34, whose first attempts stopped at a usage limit without
   returning a result.
5. `llm_study/SHA256SUMS` lists the hash of every study input, result and
   manifest; `sha256sum -c llm_study/SHA256SUMS` detects any later change.
