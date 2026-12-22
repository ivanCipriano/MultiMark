"""Figure per la tesi dai risultati del test P6 (MCSS, MultiMark B, MultiMark D).

Legge le tabelle esportate dal benchmark (report_v3/tables, aggregated, capacity_v3_*)
e scrive PNG e PDF in ./out.
"""
import json
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

TABLES = Path(sys.argv[1])      # .../report_v3/tables
AGG = Path(sys.argv[2])         # .../aggregated
CAP = Path(sys.argv[3])         # cartella che contiene capacity_v3_*
OUT = Path(sys.argv[4])
OUT.mkdir(parents=True, exist_ok=True)

VERS = [  # (method, label, nome, colore, marcatore)
    ("mcss", "main", "MCSS", "#257de0", "o"),
    ("multimark", "prudent", "MultiMark B", "#f47230", "s"),
    ("multimark", "high_capacity", "MultiMark D", "#00b894", "^"),
]
MODELS = {"qwen25_coder_7b": "Qwen2.5-Coder-7B", "deepseek_coder_6p7b": "DeepSeek-Coder-6.7B"}
LEVELS = {"L1": "L1 (HumanEval+, MBPP+)", "L2": "L2 (CodeNet)", "L3": "ClassEval"}
CFG = {("mcss", "main"): "1d3087c73439", ("multimark", "prudent"): "e52b040770df",
       ("multimark", "high_capacity"): "3fed1f1c1e24"}

plt.rcParams.update({
    "font.size": 9, "axes.spines.top": False, "axes.spines.right": False,
    "axes.grid": True, "grid.color": "#e6e6e6", "grid.linewidth": 0.6,
    "axes.edgecolor": "#888888", "axes.labelcolor": "#333333",
    "xtick.color": "#555555", "ytick.color": "#555555", "legend.frameon": False,
    "lines.linewidth": 2, "lines.markersize": 6,
})


def save(fig, name):
    fig.tight_layout()
    for ext in ("png", "pdf"):
        fig.savefig(OUT / f"{name}.{ext}", dpi=200, bbox_inches="tight")
    plt.close(fig)


def pick(df, method, label):
    lab = df["label"].fillna("")
    return df[(df["method"] == method) & (lab == label)]


# 1. Rilevazione aggregata: TPR contro numero di funzioni k ---------------------------
agg = pd.concat([pd.read_csv(p) for p in sorted(AGG.glob("aggregated_L*.csv"))])
conds = [("no attack", "Senza attacco"), ("T1.6 caps=convert", "snake_case (T1.6)"),
         ("T2.5 n=2,position=around", "Diluizione (T2.5, 2 funzioni)"),
         ("T1.4 ratio=1.0,name_kind=natural", "Rinomina di tutte le variabili (T1.4)")]
for model, mname in MODELS.items():
    fig, axes = plt.subplots(len(conds), 3, figsize=(8.2, 9.2), sharex=True, sharey=True)
    for i, (cond, ctitle) in enumerate(conds):
        for j, lvl in enumerate(["L1", "L2", "L3"]):
            ax = axes[i, j]
            for m, lab, nm, col, mk in VERS:
                d = pick(agg, m, lab)
                d = d[(d.model_id == model) & (d.level == lvl) & (d.condition == cond)].sort_values("k")
                if d.empty:
                    continue
                ax.plot(d.k, d.tpr, color=col, marker=mk, label=nm)
                ax.fill_between(d.k, d.tpr_wilson_low, d.tpr_wilson_high, color=col, alpha=0.12, lw=0)
            ax.set_xscale("log", base=2)
            ax.set_xticks([1, 2, 4, 8, 16], ["1", "2", "4", "8", "16"])
            ax.set_ylim(0, 1.03)
            if i == 0:
                ax.set_title(LEVELS[lvl], fontsize=9)
            if j == 0:
                ax.set_ylabel(f"{ctitle}\nTPR @ 1% FPR", fontsize=8)
            if i == len(conds) - 1:
                ax.set_xlabel("funzioni dello stesso utente (k)")
    axes[0, 0].legend(loc="lower right", fontsize=8)
    fig.suptitle(f"Rilevazione aggregata sul test, {mname}", fontsize=10)
    save(fig, f"aggregated_detection_{model}")

# 2. Curva per numero di siti (senza attacco) ------------------------------------------
BANDS = ["1-7", "8-12", "13-19", "20-31", "32-55", "56+"]
for model, mname in MODELS.items():
    fig, axes = plt.subplots(2, 3, figsize=(8.2, 5.2), sharey="row")
    for j, lvl in enumerate(["L1", "L2", "L3"]):
        for m, lab, nm, col, mk in VERS:
            f = CAP / f"capacity_v3_{m}_{CFG[(m, lab)]}" / f"capacity_by_sites_{m}_{model}_{lvl}_python_test.csv"
            d = pd.read_csv(f).set_index("band").reindex(BANDS)
            keep = d["n"].fillna(0) >= 20      # fasce con almeno 20 programmi
            x = [b for b, k in zip(BANDS, keep) if k]
            dd = d.loc[x]
            for r, (col_y, lo, hi) in enumerate([("tpr_at_fpr", "tpr_at_fpr_low", "tpr_at_fpr_high"),
                                                 ("message_accuracy", "message_accuracy_low", "message_accuracy_high")]):
                ax = axes[r, j]
                ax.errorbar(x, dd[col_y], yerr=[(dd[col_y] - dd[lo]).clip(lower=0), (dd[hi] - dd[col_y]).clip(lower=0)],
                            color=col, marker=mk, capsize=2, label=nm)
        axes[0, j].set_title(LEVELS[lvl], fontsize=9)
        axes[1, j].set_xlabel("siti nel programma")
    axes[0, 0].set_ylabel("TPR @ 1% FPR")
    axes[1, 0].set_ylabel("messaggio di 24 bit\nrecuperato intero")
    for ax in axes.flat:
        ax.set_ylim(-0.02, 1.03)
        ax.tick_params(axis="x", labelsize=7)
    axes[0, 0].legend(loc="lower right", fontsize=8)
    fig.suptitle(f"Rilevazione e messaggio per numero di siti, test senza attacco, {mname}\n"
                 "(solo fasce con almeno 20 programmi; barre = intervallo al 95%)", fontsize=9)
    save(fig, f"detection_by_sites_{model}")

# 3. Robustezza: T1.6 e T2.5 per livello --------------------------------------------------
att = pd.concat([pd.read_csv(TABLES / f"attacks_{l}.csv").assign(level=l) for l in ["L1", "L2", "L3"]])
main = pd.concat([pd.read_csv(TABLES / f"main_{l}.csv").assign(level=l) for l in ["L1", "L2", "L3"]])


def p(s):
    try:
        return json.loads(s)
    except Exception:
        return {}


att["P"] = att["params"].map(p)
rows = [("senza\nattacco", None, None), ("snake_case\n(T1.6)", "T1.6", {"caps": "convert"}),
        ("diluizione\n(T2.5)", "T2.5", {"n": 2, "position": "around"}),
        ("rinomina\n(T1.4)", "T1.4", {"name_kind": "natural", "ratio": 1.0})]
tpr_col = "tpr_at_fpr"
for model, mname in MODELS.items():
    fig, axes = plt.subplots(1, 3, figsize=(9.6, 3.3), sharey=True)
    for j, lvl in enumerate(["L1", "L2", "L3"]):
        ax = axes[j]
        w = 0.26
        for v, (m, lab, nm, col, mk) in enumerate(VERS):
            ys = []
            for title, a, prm in rows:
                if a is None:
                    d = pick(main, m, lab)
                    d = d[(d.model_id == model) & (d.level == lvl)]
                    ys.append(float(str(d[tpr_col].iloc[0]).split()[0]) if len(d) else float("nan"))
                else:
                    d = pick(att, m, lab)
                    d = d[(d.model_id == model) & (d.level == lvl) & (d.attack == a)]
                    d = d[d.P.map(lambda q: all(q.get(k) == val for k, val in prm.items()))]
                    ys.append(float(d[tpr_col].iloc[0]) if len(d) else float("nan"))
            xs = [i + (v - 1) * w for i in range(len(rows))]
            ax.bar(xs, ys, width=w - 0.03, color=col, label=nm)
        ax.set_xticks(range(len(rows)), [r[0] for r in rows], fontsize=7)
        ax.set_title(LEVELS[lvl], fontsize=9)
        ax.set_ylim(0, 1.03)
        ax.grid(axis="x", visible=False)
    axes[0].set_ylabel("TPR @ 1% FPR")
    axes[0].legend(loc="upper right", fontsize=7)
    fig.suptitle(f"Robustezza sul test, una funzione alla volta, {mname}", fontsize=10)
    save(fig, f"robustness_{model}")

# 4. Curva in k della troncatura (T2.4k) su L2 e ClassEval ------------------------------
for model, mname in MODELS.items():
    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.0), sharey=True)
    for j, lvl in enumerate(["L2", "L3"]):
        ax = axes[j]
        for m, lab, nm, col, mk in VERS:
            d = pick(att, m, lab)
            d = d[(d.model_id == model) & (d.level == lvl) & (d.attack == "T2.4k")].copy()
            d["k"] = d.P.map(lambda q: q.get("k"))
            d = d.sort_values("k")
            ax.plot(d.k, d[tpr_col], color=col, marker=mk, label=nm)
        ax.set_title(LEVELS[lvl], fontsize=9)
        ax.set_xlabel("funzioni tenute (k)")
        ax.set_ylim(0, 1.03)
    axes[0].set_ylabel("TPR @ 1% FPR")
    axes[1].legend(loc="lower right", fontsize=8)
    fig.suptitle(f"Troncatura a k funzioni (T2.4k), test, {mname}", fontsize=10)
    save(fig, f"truncation_k_{model}")

# 5. Impercettibilità -----------------------------------------------------------------
imp = pd.read_csv(TABLES / "imperceptibility_L1.csv")


def num(s):
    return float(str(s).split()[0])


def ci(s):
    t = str(s).split("[")[1].rstrip("]").split(",")
    return float(t[0]), float(t[1])


fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.0), sharey=True)
for j, (colname, title) in enumerate([("adversarial_logreg_auroc_oof", "Classificatore semplice"),
                                      ("adversarial_unixcoder_auroc_oof", "UniXcoder")]):
    ax = axes[j]
    w = 0.26
    for v, (m, lab, nm, col, mk) in enumerate(VERS):
        ys, lo, hi = [], [], []
        for model in MODELS:
            d = pick(imp, m, lab)
            d = d[d.model_id == model]
            y = num(d[colname].iloc[0]); a, b = ci(d[colname].iloc[0])
            ys.append(y); lo.append(y - a); hi.append(b - y)
        xs = [i + (v - 1) * w for i in range(len(MODELS))]
        ax.bar(xs, ys, width=w - 0.03, color=col, label=nm, yerr=[lo, hi], capsize=2, ecolor="#444444")
    ax.axhline(0.5, color="#888888", lw=0.8, ls=":")
    ax.set_xticks(range(len(MODELS)), list(MODELS.values()), fontsize=8)
    ax.set_title(title, fontsize=9)
    ax.set_ylim(0.4, 1.02)
    ax.grid(axis="x", visible=False)
axes[0].set_ylabel("AUROC (0,5 = indistinguibile)")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, fontsize=8, bbox_to_anchor=(0.5, -0.06))
fig.suptitle("Impercettibilità sul test L1: quanto un classificatore riconosce il codice marcato", fontsize=10)
save(fig, "imperceptibility")

# 6. T3.1: marchio originale contro marchio dell'attaccante ----------------------------
T31 = {  # dai log P6_t3_1_test_*_v3.txt: (TPR con k1, TPR con k2, senza attacco)
    ("MCSS", "qwen25_coder_7b"): (0.0135, 0.5874, 0.5874), ("MCSS", "deepseek_coder_6p7b"): (0.0093, 0.4697, 0.4697),
    ("MultiMark B", "qwen25_coder_7b"): (0.0239, 0.3374, 0.3374), ("MultiMark B", "deepseek_coder_6p7b"): (0.0153, 0.2900, 0.2900),
    ("MultiMark D", "qwen25_coder_7b"): (0.0396, 0.5471, 0.5486), ("MultiMark D", "deepseek_coder_6p7b"): (0.0247, 0.4335, 0.4357),
}
fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.0), sharey=True)
for j, (model, mname) in enumerate(MODELS.items()):
    ax = axes[j]
    w = 0.26
    for v, (title, idx) in enumerate([("senza attacco", 2), ("dopo, con la chiave originale", 0),
                                      ("dopo, con la chiave dell'attaccante", 1)]):
        ys = [T31[(nm, model)][idx] for _, _, nm, _, _ in VERS]
        shade = ["#b0b0b0", "#d9534f", "#5b5b5b"][v]
        xs = [i + (v - 1) * w for i in range(len(VERS))]
        ax.bar(xs, ys, width=w - 0.03, color=shade, label=title)
    ax.set_xticks(range(len(VERS)), [v[2] for v in VERS], fontsize=8)
    ax.set_title(mname, fontsize=9)
    ax.set_ylim(0, 0.7)
    ax.grid(axis="x", visible=False)
axes[0].set_ylabel("TPR @ 1% FPR")
h, l = axes[0].get_legend_handles_labels()
fig.legend(h, l, loc="lower center", ncol=3, fontsize=8, bbox_to_anchor=(0.5, -0.06))
fig.suptitle("Rimarcatura con un'altra chiave (T3.1), test L1", fontsize=10)
save(fig, "remarking_T3_1")
print("ok", sorted(x.name for x in OUT.glob("*.png")))
