# Frozen run record

The prompt study was run once, with the inputs below frozen before the first
session. Nothing in this list was changed during or after the run, and no
record was re-run to obtain a different result.

## Frozen inputs (SHA-256)

| File | SHA-256 |
|---|---|
| `supplementary/llm_assessment_prompt.txt` | `88cfb727e515937699ef9ed8d74ae522e892363a90da5819695de22624bda6ad` |
| `scripts/llm_assessment_schema.json` | `596d87a34958fb46c4b1d9c8cb238caaed2e9062bcd294f24ed25c7552d7950c` |
| `llm_study/zoo/entries.csv` (96 rows) | `138508458f55307e403aebde8157aae1eecdc622db976f038b1ede11e89b8c0f` |
| `llm_study/audit/entries.csv` (81 rows, 100 records) | `a46e42b9c976e35e7e136739dd5257bed21f5b9305970c4ee983027218bc27d9` |
| `llm_study/zoo/snapshot/quantumalgorithmzoo_2026-12-10.html` | `6a513017a2cdac58bd252f762787c0fb980b68f29d1e1a29fafea7585e12c9ea` |

`run.sh` refuses to start if the prompt hash differs. Every session line of
`zoo/results/manifest.csv` and `audit/results/manifest.csv` repeats the
prompt, schema and input hashes it was run with.

## Configuration

- Claude Code 2.1.335, non-interactive (`claude -p`), one isolated session per
  input row in an empty working folder, no state shared between rows.
- Model `claude-opus-5-5`, effort `high`. Tools: WebSearch and WebFetch only.
  The manifests list `claude-opus-5-5,claude-haiku-5-5`: Claude Code also calls
  `claude-haiku-5-5` as an auxiliary model for its tools; the assessment itself
  is written by `claude-opus-5-5`.
- Output constrained by the schema above.

## Execution (from the manifests, UTC)

| Set | Sessions | Started | Last session started | Result |
|---|---|---|---|---|
| Zoo | 96 | 2026-12-10 14:23 | 2026-12-10 15:21 | 96 ok |
| Audit | 81 | 2026-12-10 15:36 | 2026-12-10 21:25 | 81 ok |

All 177 sessions used the same prompt, schema, model, effort and CLI version.
Each row has exactly one successful result. In the audit set two attempts
(V33 and V34, 16:28) stopped at the subscription usage limit without
returning a result; `run.sh` was relaunched unchanged and assessed them
later. Both failed attempts remain in the manifest.

## After the run

- `analysis/` was produced by `bash llm_study/run.sh analyze`, which reads only
  the stored results and the development records of `prompt_history/`, and
  never starts a session. `analysis/zoo_development.csv` and the development
  tables of `prompt_history/` were added on 2026-12-14; the inputs and results
  of the run are unchanged.
- `SHA256SUMS` lists the hash of every file of the study (inputs, results,
  manifests, analysis); `sha256sum -c llm_study/SHA256SUMS` checks them.
- `prompt_history/` records the earlier versions of the prompt and every
  development session, which all precede the frozen run.
- On 2026-12-17 the folder `supplementary_en/` was renamed `supplementary/`. The
  prompt's path changed in this file, in `SHA256SUMS`, in `run.sh` and in the
  documentation; its content and SHA-256 are unchanged. The hash of
  `prompt_history/README.md`, which names that path, was updated in `SHA256SUMS`.
