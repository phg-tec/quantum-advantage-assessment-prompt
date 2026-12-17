# LLM assessment study

This folder applies the assessment prompt of the paper
(`supplementary/llm_assessment_prompt.txt`) to two sets with one frozen
prompt version, and compares the results with the catalogue labels and with
the manual audit.

| Set | Input | Sessions | Records |
|---|---|---|---|
| `zoo/` | every entry of the Quantum Algorithm Zoo snapshot of 2026-12-10 | 96 | 96 |
| `audit/` | every Documented record of the 100-case audit sample, with its controlled variants | 81 | 100 |

## Frozen inputs

- Prompt: `supplementary/llm_assessment_prompt.txt`, sha256 `88cfb727e515…` (full hash in `run.sh`).
- Output schema: `scripts/llm_assessment_schema.json`, sha256 `596d87a34958…`.
- Model `claude-opus-5-5`, effort `high`, tools WebSearch and WebFetch, one isolated
  `claude -p` session per row in an empty working folder (`scripts/run_llm_assessment.py`).
- Zoo snapshot: `zoo/snapshot/quantumalgorithmzoo_2026-12-10.html`
  (page "Last updated: December 8, 2026"), sha256 `6a513017a2cd…`.

`FROZEN.md` records the hashes of every frozen file and the evidence that the
study ran once with them. The two `entries.csv` files are the inputs:

- **Zoo.** Each row gives the entry name, its speedup label and description
  as the nominal claim, and the references the entry cites. The session
  identifies the headline algorithm itself: the algorithm that carries the
  entry's speedup label, or the first one the entry describes if several do.
- **Audit.** Record 1 receives only the algorithm name and one defining
  source, so the session chooses the contract as the auditor did. The audit's
  controlled variants are requested in INPUT field 8 by their task, input and
  output. Sessions never see the audited verdicts, comparators, costs or
  restrictions. Column `audited_case` maps each requested record to its
  audited record, for the comparison only.

## Running

```
bash llm_study/run.sh zoo
bash llm_study/run.sh audit
bash llm_study/run.sh analyze
```

The script refuses to run if the prompt differs from the frozen version.
`PARALLEL` sets the number of concurrent sessions (default 8). `PARALLEL=1`
runs them one after another. A session that fails, for example at a
subscription usage limit, leaves no result, and no further session starts.
Running the same command again assesses only the missing rows. Every attempt is logged in
`results/manifest.csv` with the prompt, schema and input hashes, model, effort,
CLI version and token counts. The analysis checks that all results share one
prompt version.

## Analysis

`scripts/analyze_llm_study.py` writes `analysis/`:

- `audit_pairs.csv` and `audit_confusion.csv`: prompt against the manual audit
  (Cases sheet of `audit_register.xlsx`) per record. Reported as verdict agreement and Cohen's kappa over the seven
  verdicts and over four coarse classes (favourable, negative, indeterminate,
  outside), by record class, and as agreement on the negative tier, the
  advantage type and the limiting mechanism when both assign the same verdict.
- `zoo_records.csv` and `zoo_label_by_verdict.csv`: Zoo verdicts and their
  cross-tabulation with the catalogue labels. An optional `zoo/overlap.csv`
  (`id,audited_case`) adds a comparison for entries whose identified headline
  algorithm is an audited record. It is filled after the runs, from the
  identified algorithm. An entry is paired with an audited record only when
  it identifies the same algorithm from the same defining source for the same
  task. Each audited record is paired at most once, with the entry whose task
  is closest. Entries that apply an audited algorithm to another task (Z04, Z17)
  are not paired. Neither are entries that identify another algorithm for a
  task in the register (Z25, Z41, Z61, Z62).

- `zoo_development.csv`: for each Zoo study entry, whether its headline algorithm
  was assessed during the development of the prompt, matched by algorithm and
  not by identifier (rules in `prompt_history/README.md`).

## Prompt versions and frozen run

The prompt was refined progressively on Zoo entries and audited records to
obtain assessments as accurate as possible. `prompt_history/` lists its eleven
versions and every development session. `FROZEN.md` records the frozen inputs
and the single run, and `SHA256SUMS` the hash of every study file
(`sha256sum -c llm_study/SHA256SUMS` from the repository root).

## Scope of the comparison

Because the prompt was refined progressively on the same kinds of cases, the
agreement measures how consistently the written rules reproduce the authors'
audit, not an independent out-of-sample accuracy.
