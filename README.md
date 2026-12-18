# Quantum-advantage assessment prompt

[![DOI](https://zenodo.org/badge/DOI/10.5281/zenodo.25330082.svg)](https://doi.org/10.5281/zenodo.25330082)

A prompt that writes the end-to-end cost model and assessment framework of the
article *An End-to-End Cost Model and Evidence Framework for Quantum Advantage*
(Herrero Gómez, Jimeno Morenilla, Pujol-López and Mora) as instructions for a
language-model agent. It also contains the scripts that run the prompt, and the
complete study that applied the frozen prompt to the Quantum Algorithm Zoo and to
the authors' manual audit.

Given an algorithm and its sources, the agent fixes a comparable task contract,
builds the classical and quantum end-to-end cost accounts on a common reference
machine, infers what the available upper and lower bounds support, and returns
one record per algorithm–contract pair. Each record contains a verdict, the
speedup type or ceiling, the limiting mechanism and the evidence that is missing.

The prompt operationalizes the framework. It is not a trained classifier: no
model is trained or fitted. Its outputs are single automated assessments and
should be reviewed by a person before they are used.

## How the prompt works

The prompt, `supplementary/llm_assessment_prompt.txt`, follows the order of
an assessment in the article.

| Step | What it fixes |
|---|---|
| 0 | Reference machine (a classical word-RAM driving a quantum coprocessor) and cost units |
| 1 | The task contract: input and access, output, accuracy, reliability, instances, workload and resource. Also the classical comparator and the quantum route. Record 1 is the contract that the source states for its claim; further contracts are assessed only when the input requests them |
| 2 | Problem size `N` and how every parameter scales with it |
| 3 | The most competitive admissible classical comparator, with the direction and scope of each bound |
| 4 | Two end-to-end cost accounts: construction, preparation, primitive, measurement, repetitions and postprocessing |
| 5 | Bound rules: what upper and lower bounds, and their combination, can certify |
| 6 | One of seven verdicts, with its comparator scope, logical scope and negative level |
| 7 | Speedup type in each resource model (query, end-to-end) |
| 8 | Limiting mechanism, and comparison with the nominal claim of the source |

The agent writes an assessment in prose followed by a JSON object. The
format is fixed by `scripts/llm_assessment_schema.json`. Its input has eight
fields: algorithm and defining source, task, access, guarantees, comparator,
claim, nominal claim and requested variants. Any field left empty is derived
from the cited sources. The seven verdicts are:

- Established advantage
- Advantage over best-known classical methods
- Conditional advantage
- Advantage under a named hypothesis
- No claimed advantage within scope
- Indeterminate
- Outside comparison scope

Section III of the article defines the rules and their verdict table.
Section 6 of its supplementary material describes the prompt and this study.
Where the prompt and the article differ, the article prevails.

## Repository layout

The paths are those of the article's reproducibility archive, so the frozen
hashes and the run manifests verify unchanged.

| Path | Contents |
|---|---|
| `supplementary/llm_assessment_prompt.txt` | The prompt (frozen version, SHA-256 `88cfb727e515…`) |
| `scripts/llm_assessment_schema.json` | Output schema (SHA-256 `596d87a34958…`) |
| `scripts/run_llm_assessment.py` | Runs the prompt on a CSV of algorithms, one isolated `claude -p` session per row |
| `scripts/analyze_llm_study.py` | Analysis of the study (agreement with the audit, Zoo census, development overlap) |
| `scripts/generador.py` | Reads the audit workbook (used by the analysis; it also builds the article's figures) |
| `scripts/build_zoo_entries.py` | Rebuilds the Zoo inputs of the study (`llm_study/zoo/snapshot/` and `llm_study/zoo/entries.csv`) from an Internet Archive capture of the page |
| `audit_register.xlsx` | The authors' manual audit of 100 algorithm–contract records (Cases sheet) |
| `llm_study/` | The study: inputs, every session result, manifests, analysis, prompt versions and hashes. See `llm_study/README.md` and `llm_study/FROZEN.md` |

## Requirements

- Python 3.9 or later. The analysis uses only the standard library.
- To run new assessments: [Claude Code](https://claude.com/claude-code), logged
  in, with the `claude` command on the `PATH`. The study used Claude Code 2.1.335
  with model `claude-opus-5-5` at effort `high`. Its only tools were web search
  and web fetch.

## Verify and reproduce the study

```bash
python3 scripts/build_zoo_entries.py   # downloads the Zoo page used by the study and rebuilds its inputs
sha256sum -c llm_study/SHA256SUMS      # 201 files: prompt, schema, inputs, results, analysis
bash llm_study/run.sh analyze          # regenerates llm_study/analysis/ from the stored results
```

The text of the Quantum Algorithm Zoo is not redistributed here. The first
command downloads the page that the study used (the version of 8 December 2026),
from the capture
`https://web.archive.org/web/20261217104714/https://quantumalgorithmzoo.org/`.
It checks that the page is byte-identical to the frozen snapshot, then rebuilds
the 96 input rows with the code that built them for the study. Both files are
checked against their frozen SHA-256. With a local copy of the page, use
`--html PATH` instead of downloading it.

The analysis reads only the stored results and never starts a session. Its
outputs match the files listed in `SHA256SUMS` byte for byte. Main results:

- **Audit:** the prompt assigns the audit's verdict to 82 of the 100 audited
  records (Cohen's κ = 0.77). It assigns the same coarse class (favourable,
  negative, indeterminate or outside) to 86 (κ = 0.80).
- **Zoo census:** the 96 entries of the Quantum Algorithm Zoo snapshot of
  10 December 2026 receive 33 established, 3 best-known, 7 conditional,
  20 named-hypothesis, 12 negative, 19 indeterminate and 2 outside-scope verdicts.
  For the 19 entries whose headline algorithm is an audited record, the census
  and the audit agree in 18.

The prompt was refined on Zoo entries and audited records before it was frozen.
The agreement therefore measures how consistently the written rules reproduce
the authors' audit. It is not an out-of-sample accuracy (see
`llm_study/prompt_history/`).

## Assess new algorithms

Write a CSV with at least the columns `id` and `algorithm` (name, version and
defining paper with DOI or arXiv identifier), and optionally `sources`,
`task_output`, `input_access`, `guarantees`, `comparator`, `claim`,
`nominal_claim`, `nominal_label` and `variants`. The docstring of
`scripts/run_llm_assessment.py` describes every column. Then run:

```bash
python3 scripts/run_llm_assessment.py my_algorithms.csv --parallel 2
```

The results go to `results/` next to the CSV. There is one `<id>.json` per
row, a `manifest.csv` with the prompt, schema and input hashes, model, effort
and token counts of every session, and a `summary.csv` with one line per record
and its validation flags. A row that already has a result is skipped. Each
session runs in an empty folder and uses the Claude Code login of the person
running it. Results can differ between runs.

The option `--summary` rebuilds `summary.csv` from the stored results without
starting any session. Do not use it on the folders of `llm_study/`: their
`summary.csv` is part of the frozen record listed in `SHA256SUMS`.

To repeat the study itself, use `bash llm_study/run.sh zoo` or
`bash llm_study/run.sh audit`. These commands refuse to start if the prompt
differs from the frozen version. They only assess rows that have no stored
result.

## Citation

If you use the prompt or the study, please cite the article and this
repository. Citation metadata is in `CITATION.cff`.

> Herrero Gómez, P., Jimeno Morenilla, A., Pujol-López, F., & Mora, H. (2026).
> *Quantum-advantage assessment prompt: frozen prompt, scripts and study*
> (Version 1.0.0) [Computer software]. Zenodo.
> https://doi.org/10.5281/zenodo.25330082

Version 1.0.0 is the frozen prompt and study reported in the article. The DOI
10.5281/zenodo.25330081 refers to all versions and resolves to the latest.

## License

- Prompt, schema, audit workbook and study results: Creative Commons
  Attribution 4.0 International (CC BY 4.0).
- Code in `scripts/`: MIT License (`LICENSE`).
- The Quantum Algorithm Zoo (quantumalgorithmzoo.org, by Stephen Jordan) is not
  included. `scripts/build_zoo_entries.py` rebuilds the inputs taken from it. The
  study results quote the catalogue only in short attributed fragments.
