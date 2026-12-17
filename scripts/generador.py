#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate the figures, tables and counts of the article from the audit workbook.

Usage:
  python scripts/generador.py                      # reads audit_register.xlsx
  python scripts/generador.py --excel audit_register.xlsx

Reads the sheets Cases, Evidence provenance and Task taxonomy of the workbook (values only,
standard library). Writes the five data figures as PDF to figures/, the two result tables of
the article to generated/, and the count macros used by the article (generated/counts.tex)
and the supplement (supplementary/generated/counts.tex). Dependencies: Python 3.9+ and matplotlib.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import re
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

M = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
R = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
P = "http://schemas.openxmlformats.org/package/2006/relationships"
NS = {"m": M}

EXAMPLE = "A01-2"
# Exponentes explícitos que constan en la columna «g y k» de estos cuatro casos.
# No extrapolamos esta regla a otras fichas con regímenes condicionales, limsup o intervalos.
SCALINGS = {
    "A01-1": (1.0, 0.5, "N", "Oracle query model", "Grover"),
    "A60-1": (1.0, 2/3, "N", "Oracle query model", "Element distinctness"),
    "A66-1": (math.log((1 + math.sqrt(33))/4, 2), 0.5, "N", "Oracle query model", "NAND evaluation"),
    "A68-1": (2.0, 1.5, "n", "Adjacency-matrix oracle", "Minimum spanning tree"),
}
TITLES = {
    "Established advantage": "Established",
    "Advantage over best-known classical methods": "Best-known",
    "Conditional advantage": "Conditional",
    "Advantage under a named hypothesis": "Named hypothesis",
    "No claimed advantage within scope": "No claimed advantage",
    "Indeterminate": "Indeterminate",
    "Outside comparison scope": "Outside scope",
}
DISC = {
    "Difiere: baseline no óptima o no admisible": "Classical baseline",
    "Difiere: contrato o modelo distinto": "Task / access contract",
    "Difiere: no cuenta la interfaz": "Missing interface cost",
    "Difiere: supone que un parámetro no crece": "Parameter scaling",
}
LEVELS = [
    ("(i) de ruta", "(i) Evaluated route only"),
    ("(ii) universal", "(ii) Task-level, universal"),
    ("(ii) bajo hipótesis de parámetros", "(ii) Task-level, parameter-restricted"),
    ("(iii), con su condición", "(iii) Polylogarithmic ceiling"),
]
MECHANISMS = [
    ("Interface bottleneck (compartido)", "Shared interface"),
    ("Interface bottleneck (específico)", "Route-specific interface"),
    ("Classical competition", "Classical competition"),
    ("Quantum overhead", "Quantum overhead"),
]
DATA_FIELDS = [
    "id", "algorithm", "family", "class", "in_sample", "verdict", "advantage_type",
    "mechanism", "discrepancy", "evidence_core", "negative_level",
    "classical_exponent", "quantum_exponent", "g_figure", "k_figure", "scale_variable", "model_figure",
]


def a1col(ref: str) -> int:
    letters = re.match(r"[A-Z]+", ref).group(0)
    v = 0
    for ch in letters:
        v = 26 * v + ord(ch) - 64
    return v - 1


def load_xlsx_sheet(path: Path, name: str = "Casos") -> dict[int, list[str]]:
    """Lee exclusivamente los VALORES de una hoja XLSX, respetando sharedStrings/inlineStr.

    No interpreta ni modifica fórmulas (la hoja Casos contiene los campos textuales
    utilizados como entrada). Evita dependencias de suites ofimáticas.
    """
    with zipfile.ZipFile(path) as z:
        root = ET.fromstring(z.read("xl/workbook.xml"))
        rels = ET.fromstring(z.read("xl/_rels/workbook.xml.rels"))
        mapping = {r.attrib["Id"]: r.attrib["Target"] for r in rels}
        sheet = next((s for s in root.findall("m:sheets/m:sheet", NS) if s.get("name") == name), None)
        if sheet is None:
            raise ValueError(f"No existe la hoja {name!r}")
        target = mapping[sheet.attrib[f"{{{R}}}id"]]
        if target.startswith("/"):
            target = target.lstrip("/")
        elif not target.startswith("xl/"):
            target = "xl/" + target
        shared = []
        if "xl/sharedStrings.xml" in z.namelist():
            ss = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in ss.findall("m:si", NS):
                shared.append("".join(t.text or "" for t in si.findall(".//m:t", NS)))
        xml = ET.fromstring(z.read(target))
        result = {}
        for row in xml.findall("m:sheetData/m:row", NS):
            cells = {}
            for cell in row.findall("m:c", NS):
                ref = cell.attrib["r"]
                typ = cell.get("t", "")
                v = cell.find("m:v", NS)
                if typ == "inlineStr":
                    val = "".join(t.text or "" for t in cell.findall(".//m:is/m:t", NS))
                elif v is None:
                    val = ""
                elif typ == "s":
                    val = shared[int(v.text)]
                else:
                    val = v.text or ""
                cells[a1col(ref)] = val
            result[int(row.get("r"))] = [cells.get(i, "") for i in range(max(cells, default=-1) + 1)]
        return result


def get_case(rows, code):
    return next(r for r in rows if r["id"] == code)


def require_case(rows, code, expected_verdict):
    r = get_case(rows, code)
    if r["verdict"] != expected_verdict:
        raise ValueError(f"{code} ya no tiene el veredicto previsto ({r['verdict']}). Revisar el diseño de la figura.")
    return r


def setup_matplotlib():
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update({
        "font.family": "DejaVu Sans", "font.size": 10, "axes.titlesize": 12,
        "axes.labelsize": 10, "figure.dpi": 110, "savefig.dpi": 240,
        "axes.spines.top": False, "axes.spines.right": False,
        "axes.edgecolor": "#CFD6DF", "axes.labelcolor": "#28374A",
        "xtick.color": "#526174", "ytick.color": "#28374A",
        "grid.color": "#E8EDF2", "axes.axisbelow": True,
        "svg.fonttype": "none", "svg.hashsalt": "TQE-2026-11-03-final", "pdf.fonttype": 42,
    })
    return plt

NAVY = "#1A324A"
TEAL = "#177D80"
CORAL = "#B65B4E"
BLUE = "#5079A5"
GRAY = "#64748B"
BG = "#FAFBFC"


def save_fig(fig, folder: Path, name: str):
    fig.savefig(folder / f"{name}.pdf", bbox_inches="tight", facecolor="white",
                metadata={"CreationDate": None, "ModDate": None})


def fig01(rows, dest: Path, plt):
    """Single-column figure: (a) verdicts grouped by outcome, (b) relation of each record to its nominal claim."""
    sample = [r for r in rows if r["in_sample"] == "1"]
    counts = collections.Counter(r["verdict"] for r in sample)
    for verdict in TITLES: counts.setdefault(verdict, 0)
    dis = collections.Counter(r["discrepancy"] for r in sample)
    if sum(counts[v] for v in TITLES) != len(sample) or len(sample) != 100:
        raise ValueError("Los siete veredictos de la Figura 3 deben sumar 100 casos")
    order = list(TITLES)
    groups = [("Favorable", order[:4], [TEAL, TEAL, BLUE, BLUE]), ("Negative", order[4:5], [CORAL]),
              ("Open", order[5:6], [GRAY]), ("Outside", order[6:7], ["#ABB4BE"])]
    rel = [("Matches the nominal claim", "Coincide", "#ABB4BE"),
           ("Comparator mismatch", "Difiere: baseline no óptima o no admisible", BLUE),
           ("Different contract", "Difiere: contrato o modelo distinto", BLUE),
           ("Unaccounted interface cost", "Difiere: no cuenta la interfaz", BLUE),
           ("Uncontrolled parameter scaling", "Difiere: supone que un parámetro no crece", BLUE),
           ("No comparable claim", "No aplica", "#D5DAE0")]
    if sum(dis[k] for _, k, _ in rel) != len(sample):
        raise ValueError("Categorías de discrepancia no reconocidas")
    fig, ax = plt.subplots(2, 1, figsize=(3.5, 4.9), gridspec_kw={"height_ratios": [8.6, 6]})
    fig.set_facecolor("white")
    y, labels, vals, cols, spans = [], [], [], [], []
    pos = 0.0
    for name, members, colors in groups:
        start = pos
        for m, c in zip(members, colors):
            y.append(pos); labels.append(TITLES[m]); vals.append(counts[m]); cols.append(c); pos += 1
        spans.append((name, start, pos - 1, sum(counts[m] for m in members)))
        pos += .45
    a = ax[0]
    a.barh(y, vals, height=.68, color=cols)
    a.set_yticks(y, labels, fontsize=7.5); a.invert_yaxis()
    a.set_xlim(0, 47); a.tick_params(axis="x", labelsize=7); a.grid(axis="x")
    for yi, v in zip(y, vals): a.text(v + .5, yi, str(v), va="center", fontsize=7, color=NAVY)
    for name, y0, y1, total in spans:
        a.plot([48.5, 48.5], [y0 - .3, y1 + .3], color=NAVY, lw=.8, clip_on=False)
        a.text(49.3, (y0 + y1) / 2, f"{name}\n{total}", va="center", ha="left", fontsize=7, color=NAVY, clip_on=False)
    a.set_title("(a) Verdicts", loc="left", fontsize=8.5, weight="bold", color=NAVY)
    b = ax[1]
    ry = list(range(len(rel)))
    rv = [dis[k] for _, k, _ in rel]
    b.barh(ry, rv, height=.62, color=[c for *_, c in rel])
    b.set_yticks(ry, [l for l, *_ in rel], fontsize=7.5); b.invert_yaxis()
    b.set_xlim(0, 47); b.tick_params(axis="x", labelsize=7); b.grid(axis="x")
    b.set_xlabel("Records", fontsize=7.5)
    for yi, v in zip(ry, rv): b.text(v + .5, yi, str(v), va="center", fontsize=7, color=NAVY)
    b.plot([48.5, 48.5], [.7, 4.3], color=NAVY, lw=.8, clip_on=False)
    b.text(49.3, 2.5, f"Differs\n{sum(rv[1:5])}", va="center", ha="left", fontsize=7, color=NAVY, clip_on=False)
    b.set_title("(b) Relation to the nominal claim", loc="left", fontsize=8.5, weight="bold", color=NAVY)
    fig.subplots_adjust(left=.42, right=.83, hspace=.42, top=.95, bottom=.09)
    save_fig(fig, dest, "verdicts_and_discrepancies")
    plt.close(fig)
    return {"verdict_counts": counts, "discrepancy_counts": dis}


def fig05(rows, xlsx: Path, dest: Path, plt):
    """Bubble chart of the scientific records by verdict (x) and task family (row and colour); area = records."""
    verdict = {r["id"]: r["verdict"] for r in rows if r["in_sample"] == "1"}
    taxonomy = sheet_rows(xlsx, "Task taxonomy")
    if sorted(r["Case ID"] for r in taxonomy) != sorted(verdict):
        raise ValueError("La taxonomía de tareas no cubre exactamente los 100 casos")
    if any(v == "Advantage over best-known classical methods" for v in verdict.values()):
        raise ValueError("Hay casos best-known: añadir su columna a la Figura 5")
    columns = [("Established advantage", "Established"), ("Conditional advantage", "Conditional"),
               ("Advantage under a named hypothesis", "Named\nhypothesis"),
               ("No claimed advantage within scope", "No claimed\nadvantage"),
               ("Indeterminate", "Indeterminate"), ("Outside comparison scope", "Outside scope")]
    table = collections.Counter((r["Task family"], verdict[r["Case ID"]]) for r in taxonomy)
    totals = collections.Counter(r["Task family"] for r in taxonomy)
    families = sorted(totals, key=lambda f: (-totals[f], f))
    short = {"Search, decision and optimization": "Search, decision\nand optimization",
             "Learning and data analysis": "Learning and\ndata analysis",
             "Numerical computation": "Numerical\ncomputation",
             "Physical simulation and state preparation": "Physical simulation\nand state preparation",
             "Sampling and statistical estimation": "Sampling and\nstatistical estimation",
             "Algebraic and number-theoretic problems": "Algebraic and\nnumber theoretic"}
    # Validated categorical palette (adjacent pairs pass the CVD and normal-vision checks); ink keeps numbers legible.
    palette = [("#257DE0", "white"), ("#F47230", NAVY), ("#00B894", NAVY), ("#F2A600", NAVY), ("#EE7FAC", NAVY), ("#008A17", "white")]
    if len(families) > len(palette):
        raise ValueError("Más familias de tarea que colores en la Figura 5")
    fig = plt.figure(figsize=(6.3, 4.0))
    fig.set_facecolor("white")
    key = fig.add_axes([.03, .015, .94, .09])
    a = fig.add_axes([.03, .265, .94, .72])
    area = 70  # pt^2 per record: bubble area is proportional to the number of records
    for i, f in enumerate(families):
        color, ink = palette[i]
        key.add_patch(plt.Rectangle((i, 0), .985, 1, color=color, linewidth=0))
        key.text(i + .49, .5, short.get(f, f), ha="center", va="center", fontsize=6.4, color=ink, linespacing=1.15)
        for j, (v, _) in enumerate(columns):
            n = table[(f, v)]
            if not n: continue
            a.scatter(j, i, s=area * n, color=color, edgecolor="white", linewidth=.7, zorder=3)
            if n >= 4: a.text(j, i, str(n), ha="center", va="center", fontsize=7, color=ink, zorder=4)
            else: a.text(j + .16 + .04 * n, i - .2, str(n), ha="left", va="center", fontsize=6.5, color=NAVY, zorder=4)
    key.set_xlim(0, len(families)); key.set_ylim(0, 1); key.axis("off")
    key.text(0, 1.12, "Task family", ha="left", va="bottom", fontsize=7, color=NAVY, weight="bold")
    col_tot = collections.Counter(verdict.values())
    a.set_xticks(range(len(columns)), [f"{lab}\n({col_tot[v]})" if "\n" not in lab else f"{lab} ({col_tot[v]})" for v, lab in columns], fontsize=7,
                 rotation=0, ha="center")
    a.set_yticks([])
    a.tick_params(length=0, pad=4)
    a.set_xlim(-.5, len(columns) - .5); a.set_ylim(len(families) - .45, -.6)
    a.grid(False)
    for side in ("top", "right", "left"): a.spines[side].set_visible(False)
    a.spines["bottom"].set_color("#CFD6DF")
    save_fig(fig, dest, "verdicts_by_task_family")
    plt.close(fig)


def fig02(rows, dest, plt):
    pairs = [
        ("Grover search", "A01-1", EXAMPLE, "Θ(N)  →  Θ(N^1/2) queries", "S = O(1) · explicit list"),
        ("Element distinctness", "A60-1", "A60-2", "Θ(N)  →  Θ(N^2/3) queries", "S = O(1) · explicit words"),
        ("NAND evaluation", "A66-1", "A66-2", "Θ(N^α)  →  Θ(N^1/2) queries", "S = O(1) · classical leaves"),
    ]
    for _, pos, neg, *_ in pairs:
        require_case(rows, pos, "Established advantage")
        require_case(rows, neg, "No claimed advantage within scope")
    fig, ax = plt.subplots(figsize=(11.2, 5.1))
    ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
    ax.text(.03, 1.025, "Advantage depends on the data-access contract", fontsize=15, weight="bold", color=NAVY)
    ax.text(.305, .89, "Coherent query access", ha="center", weight="bold", color=TEAL, fontsize=11)
    ax.text(.745, .89, "Classical-only explicit access", ha="center", weight="bold", color=CORAL, fontsize=11)
    from matplotlib.patches import FancyBboxPatch
    for i, (title, pos, neg, left, right) in enumerate(pairs):
        y = .67-i*.255
        ax.text(.025, y+.095, title, weight="bold", fontsize=10.5, color=NAVY)
        for x,color in ((.14, TEAL),(.57,CORAL)):
            ax.add_patch(FancyBboxPatch((x,y-.09),.36,.165,boxstyle="round,pad=.008,rounding_size=.018",linewidth=1.4,edgecolor=color,facecolor="white"))
        ax.text(.32,y+.03,pos,ha="center",va="center",fontsize=10,weight="bold",color=TEAL)
        ax.text(.32,y-.035,left,ha="center",va="center",fontsize=9,color=NAVY)
        ax.text(.75,y+.03,neg,ha="center",va="center",fontsize=10,weight="bold",color=CORAL)
        ax.text(.75,y-.035,right,ha="center",va="center",fontsize=9,color=NAVY)
        ax.annotate("",xy=(.567,y-.003),xytext=(.505,y-.003),arrowprops={"arrowstyle":"->","color":GRAY,"lw":1.8})
    ax.text(.5,-.035, "Query complexity on the left; task-level ceiling in the reference hybrid machine on the right.", ha="center",fontsize=9,color=GRAY)
    ax.text(.5,-.092, "A01-2 is an illustrative contract, excluded from all sample counts.", ha="center",fontsize=9,color=GRAY)
    save_fig(fig,dest,"access_contracts")
    plt.close(fig)


def fig03(rows,dest,plt):
    reps=[]
    for key in ("A01-1","A60-1","A66-1","A68-1"):
        r=require_case(rows,key,"Established advantage")
        g=float(r["g_figure"]); k=float(r["k_figure"])
        if not (.0<g<1 and k>1): raise ValueError(f"Exponente incorrecto {key}")
        reps.append((key,g,k))
    label={"A01-1":"Grover","A60-1":"Element distinctness","A66-1":"NAND","A68-1":"Minimum spanning tree"}
    fig,ax=plt.subplots(figsize=(8.4,3.75))
    y=range(len(reps))
    for i,(key,g,k) in enumerate(reps):
        ax.plot([0,g],[i,i],color="#CDDCE0",lw=3,zorder=1)
        ax.scatter([g],[i],s=110,color=TEAL,edgecolors="white",lw=1.5,zorder=3)
        ax.text(g+.018,i,f"g = {g:.3f}    k = {k:.3f}",va="center",fontsize=9.5,color=NAVY)
    ax.set_yticks(list(y),[f"{label[key]}  ·  {key}" for key,_,_ in reps]); ax.invert_yaxis()
    ax.set_xlim(0,.78);ax.set_xticks([0,.1,.2,.3,.4,.5,.6,.7]); ax.set_xlabel("Relative speedup exponent  g")
    ax.grid(axis="x")
    ax.set_title("Relative speedup degree in established query models",loc="left",pad=19,weight="bold",color=NAVY)
    fig.text(.09,-.035,"k = 1 / (1 − g); C_C and C_Q use the same oracle-query resource measure.",fontsize=9,color=GRAY)
    fig.subplots_adjust(left=.29,right=.98,top=.85,bottom=.15)
    save_fig(fig,dest,"relative_exponent")
    plt.close(fig)


def parameter_rows(rows):
    # Only the supported A01-3 parallel-query work curve is plotted.
    require_case(rows,"A01-3","No claimed advantage within scope")
    result=[]
    for i in range(81):
        a=i/100
        result.append({"case_id":"A01-3","parameter":"a (D = N^a)","parameter_value":f"{a:.4f}","exponent_value":f"{min(a,.5):.6f}","exponent_kind":"Certified query-work curve", "model":"Parallel query work"})
    return result


def fig04(regimes,dest,plt):
    a=[r for r in regimes if r["case_id"]=="A01-3"]
    fig,ax=plt.subplots(figsize=(7.5,4.2))
    xa=[float(r["parameter_value"]) for r in a]; ya=[float(r["exponent_value"]) for r in a]
    ax.plot(xa,ya,color=TEAL,lw=2.7)
    ax.fill_between(xa,0,ya,color=TEAL,alpha=.12)
    ax.axvline(.5,ls="--",lw=1,color=GRAY)
    ax.text(.51,.09,"Grover saturation",fontsize=9,color=GRAY)
    ax.set(xlim=(0,.8),ylim=(0,.56),xlabel="Coherence-depth exponent  a",ylabel="Query-work exponent  g")
    ax.set_title("Depth-limited search in parallel query work",weight="bold",loc="left",color=NAVY,pad=14)
    ax.grid(alpha=.9)
    fig.text(.12,-.025,"A01-3 is a = 0; positive a describes the same parallel-query work family.",fontsize=9,color=GRAY)
    fig.subplots_adjust(left=.12,right=.97,top=.84,bottom=.18)
    save_fig(fig,dest,"parameter_regions")
    plt.close(fig)


def escape_latex(s):
    for a,b in [("\\",r"\textbackslash{}"),("&",r"\&"),("%",r"\%"),("_",r"\_"),("#",r"\#"),("{",r"\{"),("}",r"\}")]:
        s=s.replace(a,b)
    return s


def make_table1(rows,dest):
    sample=[r for r in rows if r["in_sample"]=="1"]
    negatives=[r for r in sample if r["verdict"]=="No claimed advantage within scope"]
    levels=collections.Counter(r["negative_level"] for r in negatives)
    mechanisms=collections.Counter(r["mechanism"] for r in negatives)
    lv=[{"scope":name,"count":levels[raw],"kind":"Negative scope"} for raw,name in LEVELS]
    mc=[{"scope":name,"count":mechanisms[raw],"kind":"Primary mechanism"} for raw,name in MECHANISMS]
    if sum(q["count"] for q in lv)!=len(negatives): raise ValueError("Niveles incompletos")
    if sum(q["count"] for q in mc)!=len(negatives): raise ValueError("Mecanismos incompletos")
    lines = [
        r"\begin{table}[t]", r"\centering",
        r"\caption{Primary scope and mechanism of negative assessments.}",
        r"\label{tab:negative-assessments}",
        r"\begin{tabularx}{\columnwidth}{@{}Xr@{}}", r"\toprule",
    ]
    for heading, entries in [("Primary scope", lv), ("Primary mechanism", mc)]:
        lines.append(r"\textbf{" + heading + r"} & \textbf{Cases} \\")
        lines.append(r"\midrule")
        for entry in entries:
            lines.append(f"{escape_latex(entry['scope'])} & {entry['count']}" + r" \\")
        lines.append(f"Total & {len(negatives)}" + r" \\")
        lines.append(r"\midrule" if heading == "Primary scope" else r"\bottomrule")
    lines.extend([r"\end{tabularx}", r"\end{table}"])
    (dest/"negatives_table.tex").write_text("\n".join(lines)+"\n",encoding="utf-8")
    return {"levels":levels,"mechanisms":mechanisms}


def make_table2(rows,dest):
    # Representative decisions link each scoped result to its controlling cost/evidence.
    selected=[
        ("A01-1","Coherent unstructured-search oracle","Established query advantage","Matched classical and quantum query bounds certify the relative type."),
        ("A55-2","Mean estimation through controller-issued classical reads","Bounded end-to-end speedup ceiling, level (ii)","Transferred randomized read floor and matching classical sampling work."),
        ("A60-1 / A60-2","Coherent value queries / controller-readable explicit words","Established query type / bounded end-to-end ceiling","Input access selects the coherent-query or classical-read bounds supporting the conclusion."),
        ("A37-1 / A37-2","Compact local Hamiltonian: scalar observable / full classical amplitudes","Named-hypothesis task / polylogarithmic full-output ceiling","Observable hardness premise / writing floor and classical propagation bound in the stated regime."),
        ("A66-1","Balanced NAND tree with coherent leaf queries","Established relative query degree","The matched classical baseline fixes the degree associated with the quantum query bound."),
        ("A69-1","Ideal Boson Sampling under its sampling-hardness premise","Named-hypothesis advantage","The named hardness premise determines the evidence-conditioned scope."),
        ("A81-1","Poisson FEM scalar functional with quantum and classical upper guarantees","Indeterminate comparison","An aligned necessary classical-cost bound is required for a ratio certificate."),
    ]
    verifier={"A01-1":"Established advantage","A55-2":"No claimed advantage within scope","A60-1":"Established advantage","A60-2":"No claimed advantage within scope","A37-1":"Advantage under a named hypothesis","A37-2":"No claimed advantage within scope","A66-1":"Established advantage","A69-1":"Advantage under a named hypothesis","A81-1":"Indeterminate"}
    for code, expected in verifier.items(): require_case(rows,code,expected)
    tab=[{"case_id":c,"contract":contract,"assessment":assessment,"framework_use":use} for c,contract,assessment,use in selected]
    l=[r"\begin{table*}[t]",r"\centering",r"\caption{Decisions produced by the assessment procedure: the contract, supported conclusion, and controlling cost or evidence.}",r"\label{tab:representative-cases}",r"\small",r"\renewcommand{\arraystretch}{1.12}",r"\begin{tabularx}{\textwidth}{@{}>{\raggedright\arraybackslash}p{.13\textwidth}>{\raggedright\arraybackslash}X>{\raggedright\arraybackslash}X>{\raggedright\arraybackslash}X@{}}",r"\toprule",r"Case & Contract and evidence & Supported conclusion & Controlling cost or evidence \\",r"\midrule"]
    for r in tab:
        l.append(" & ".join(escape_latex(str(r[k])) for k in ("case_id","contract","assessment","framework_use"))+r" \\")
    l += [r"\bottomrule",r"\vspace{1pt}",r"\end{tabularx}",r"\vspace{2pt}",r"\parbox{0.96\textwidth}{\footnotesize Each conclusion uses the access, accuracy, parameter and resource assumptions of its case record. Paired rows identify the contract component selecting the supporting bound.}",r"\end{table*}"]
    (dest/"representative_cases_table.tex").write_text("\n".join(l)+"\n",encoding="utf-8")


def sheet_rows(xlsx: Path, name: str) -> list[dict]:
    """Rows of a workbook sheet as dictionaries keyed by its first-row headers."""
    sheet = load_xlsx_sheet(xlsx, name)
    headers = sheet[1]
    return [dict(zip(headers, sheet[i] + [""] * (len(headers) - len(sheet[i])))) for i in sorted(sheet) if i > 1]


def extract_register(xlsx: Path):
    records = sheet_rows(xlsx, "Cases")
    provenance = sheet_rows(xlsx, "Evidence provenance")
    core = {}
    for row in provenance:
        for code in re.findall(r"A\d+-\d+", row["Linked cases"]):
            core.setdefault(code, row["Nucleus"])
    mechanism = {"Shared-interface bottleneck":"Interface bottleneck (compartido)", "Route-specific interface bottleneck":"Interface bottleneck (específico)", "Classical competition":"Classical competition", "Quantum overhead":"Quantum overhead"}
    discrepancy = {"Matches nominal scope":"Coincide", "Not applicable":"No aplica", "Comparator mismatch":"Difiere: baseline no óptima o no admisible", "Different computational contract":"Difiere: contrato o modelo distinto", "Unaccounted interface cost":"Difiere: no cuenta la interfaz", "Uncontrolled parameter scaling":"Difiere: supone que un parámetro no crece"}
    level = {"(ii) universal":"(ii) universal", "(ii) parameter-restricted":"(ii) bajo hipótesis de parámetros", "(iii) conditional":"(iii), con su condición", "(i) route-specific":"(i) de ruta", "Not applicable":""}
    result = []
    for row in records:
        code = row["Case ID"]
        item = dict.fromkeys(DATA_FIELDS, "")
        item.update(id=code, algorithm=row["Algorithm"], family=row["Family"], **{"class":row["Record class"]}, in_sample="1" if row["In 100-case sample"]=="Yes" else "0", verdict=row["Verdict"], advantage_type=row["Advantage type"], mechanism=mechanism.get(row["Limiting mechanism"],row["Limiting mechanism"]), discrepancy=discrepancy[row["Nominal-claim discrepancy"]], evidence_core=core.get(code,""), negative_level=level[row["Negative tier"]])
        if code in SCALINGS:
            cc,cq,var,model,label=SCALINGS[code]
            item.update(classical_exponent=f"{cc:.8f}",quantum_exponent=f"{cq:.8f}",g_figure=f"{1-cq/cc:.8f}",k_figure=f"{cc/cq:.8f}",scale_variable=var,model_figure=model)
        result.append(item)
    assert len(result)==101 and sum(r["in_sample"]=="1" for r in result)==100
    return result


VERDICTS = ["Established advantage", "Advantage over best-known classical methods", "Conditional advantage",
            "Advantage under a named hypothesis", "No claimed advantage within scope", "Indeterminate",
            "Outside comparison scope"]


def write_counts(xlsx: Path, root: Path, folder: Path):
    """Count macros (\\Audit...) for the article and the supplement, computed from the workbook."""
    sample = [r for r in sheet_rows(xlsx, "Cases") if r["In 100-case sample"] == "Yes"]
    provenance = sheet_rows(xlsx, "Evidence provenance")
    taxonomy = sheet_rows(xlsx, "Task taxonomy")
    assert sorted(r["Case ID"] for r in taxonomy) == sorted(r["Case ID"] for r in sample)
    counts = collections.Counter(r["Verdict"] for r in sample)
    disc = collections.Counter(r["Nominal-claim discrepancy"] for r in sample)
    neg = [r for r in sample if r["Verdict"] == VERDICTS[4]]
    tiers = collections.Counter(r["Negative tier"] for r in neg)
    mech = collections.Counter(r["Limiting mechanism"] for r in neg)
    restricted = lambda r: r["Contract origin"] == "Audit-restricted source-linked contract"
    subfamilies = {(r["Task family"], r["Task subfamily"]) for r in taxonomy}
    macros = {
        "Scientific": len(sample), "Documented": sum(r["Record class"] == "Documented" for r in sample),
        "Variants": sum(r["Record class"] == "Controlled variant" for r in sample),
        "Families": len({r["Family"] for r in sample}), "TaskFamilies": len({f for f, _ in subfamilies}),
        "TaskSubfamilies": len(subfamilies), "ProvenanceGroups": len(provenance),
        "PositiveGroups": sum(int(r["Positive case count"]) > 0 for r in provenance),
        "QueryPositive": counts[VERDICTS[0]] + counts[VERDICTS[2]],
        "EndToEndTypes": sum(r["End-to-end speedup type"] != "Not determined" for r in sample),
        "Established": counts[VERDICTS[0]], "BestKnown": counts[VERDICTS[1]], "Conditional": counts[VERDICTS[2]],
        "Named": counts[VERDICTS[3]], "Negative": counts[VERDICTS[4]], "Indeterminate": counts[VERDICTS[5]],
        "Outside": counts[VERDICTS[6]], "Favorable": sum(counts[v] for v in VERDICTS[:4]),
        "Coincidences": disc["Matches nominal scope"], "NotCompared": disc["Not applicable"],
        "Discrepancies": sum(n for k, n in disc.items() if k not in ("Matches nominal scope", "Not applicable")),
        "DiscComparator": disc["Comparator mismatch"], "DiscContract": disc["Different computational contract"],
        "DiscInterface": disc["Unaccounted interface cost"], "DiscParameter": disc["Uncontrolled parameter scaling"],
        "TierRoute": tiers["(i) route-specific"], "TierUniversal": tiers["(ii) universal"],
        "TierRestricted": tiers["(ii) parameter-restricted"], "TierConditional": tiers["(iii) conditional"],
        "TierBounded": tiers["(ii) universal"] + tiers["(ii) parameter-restricted"],
        "MechShared": mech["Shared-interface bottleneck"], "MechRoute": mech["Route-specific interface bottleneck"],
        "MechClassical": mech["Classical competition"], "MechOverhead": mech["Quantum overhead"],
        "NegVariants": sum(r["Record class"] == "Controlled variant" for r in neg),
        "NegRestricted": sum(r["Record class"] == "Documented" and restricted(r) for r in neg),
        "NegSourceLinked": sum(r["Record class"] == "Documented" for r in neg),
        "NegProbes": sum(r["Record class"] == "Controlled variant" or restricted(r) for r in neg),
        "SearchQueryPositive": len(re.findall(r"A\d+-\d+", provenance[0]["Query-positive cases"])),
    }
    text = "% Generated by scripts/generador.py from the audit workbook; do not edit.\n"
    text += "".join("\\newcommand{\\Audit" + k + "}{" + str(v) + "}\n" for k, v in macros.items())
    for path in (folder / "counts.tex", root / "supplementary/generated/counts.tex"):
        path.write_text(text, encoding="utf-8")


def main():
    root = Path(__file__).resolve().parents[1]
    ap=argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--excel",type=Path,default=root/"audit_register.xlsx",help="audit workbook (default: audit_register.xlsx)")
    args=ap.parse_args()
    figures, generated = root/"figures", root/"generated"
    figures.mkdir(exist_ok=True); generated.mkdir(exist_ok=True)
    data=extract_register(args.excel)
    regimes=parameter_rows(data)
    plt=setup_matplotlib()
    fig01(data,figures,plt)
    fig02(data,figures,plt)
    fig03(data,figures,plt)
    fig04(regimes,figures,plt)
    fig05(data,args.excel,figures,plt)
    negative=make_table1(data,generated)
    make_table2(data,generated)
    write_counts(args.excel,root,generated)
    sample=[r for r in data if r["in_sample"]=="1"]
    summary={
        "source":args.excel.name,"source_sha256":hashlib.sha256(args.excel.read_bytes()).hexdigest(),
        "count_sample":len(sample),"count_total":len(data),
        "verdicts":{v:sum(r["verdict"]==v for r in sample) for v in TITLES},
        "negative_levels":dict(negative["levels"]),
    }
    print(json.dumps(summary,indent=2,ensure_ascii=False))
    print(f"Figures written to {figures.relative_to(root)}/, tables and counts to {generated.relative_to(root)}/")

if __name__=="__main__":
    main()
