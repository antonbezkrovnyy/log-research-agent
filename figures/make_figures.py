# -*- coding: utf-8 -*-
"""Figures for the grammar-induction deep-research report."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
from matplotlib.patches import FancyBboxPatch
import numpy as np
import os

OUT = os.path.dirname(os.path.abspath(__file__))

# ---------- shared style ----------
plt.rcParams.update({
    "font.family": "DejaVu Sans",
    "font.size": 9,
    "axes.edgecolor": "#444444",
    "figure.dpi": 150,
})
C = {
    "theory":   "#4C72B0",
    "oracle":   "#55A868",
    "white":    "#8172B3",
    "nooracle": "#C44E52",
    "llm":      "#DD8452",
    "proto":    "#64B5CD",
    "log":      "#937860",
    "pbe":      "#8C8C8C",
}

# ============================================================
# Figure 1: taxonomy / landscape
# ============================================================
fig, ax = plt.subplots(figsize=(11.5, 7.2))
ax.set_xlim(0, 100)
ax.set_ylim(0, 100)
ax.axis("off")

def box(x, y, w, h, color, title, lines, tcolor="white", fs=7.6):
    b = FancyBboxPatch((x, y), w, h,
                       boxstyle="round,pad=0.6,rounding_size=1.6",
                       linewidth=0.8, edgecolor="#333333", facecolor=color)
    ax.add_patch(b)
    ax.text(x + w/2, y + h - 3.4, title, ha="center", va="center",
            fontsize=8.6, fontweight="bold", color=tcolor)
    ax.text(x + w/2, y + (h - 6.5)/2, "\n".join(lines), ha="center",
            va="center", fontsize=fs, color=tcolor, linespacing=1.45)

# central problem
box(34, 44, 32, 13, "#2F2F2F",
    "Индукция исполняемой грамматики\nпо RAW-наблюдениям",
    ["без oracle, без adapter, без кода под формат"], fs=7.2)

# top: theory
box(5, 82, 42, 15, C["theory"], "Теория обучаемости",
    ["Gold 1967: суперфинитные классы не выводятся",
     "из одних позитивных данных; Angluin: tell-tale sets;",
     "L* / MAT: membership + equivalence queries;",
     "PAC-обучение DFA; неразрешимость неоднозначности CFG"])
box(53, 82, 42, 15, C["theory"], "Синтез программ (PBE / IPS)",
    ["PROSE / FlashFill / FlashExtract (DSL + VSA);",
     "CEGIS: контрпример как топливо синтеза;",
     "SynPeg (SAS 2026): PEG из I/O-примеров без oracle;",
     "HyGenar (ACL 2025): LLM + генетика, BNF из примеров"])

# middle row
box(2, 56, 30, 22, C["oracle"], "Black-box + membership oracle",
    ["GLADE (PLDI 2017)",
     "Arvada (ASE 2021)",
     "TreeVada (ICSE 2024)",
     "Kedavra (ASE 2024)",
     "NatGI (2025, LLM-guided)",
     "REINAM (FSE 2019, PCFG)"])
box(68, 56, 30, 22, C["white"], "White-box (программа + трассы)",
    ["AUTOGRAM (FSE 2016, taint)",
     "Mimid (FSE 2020, control flow)",
     "STALAGMITE (2024, symbolic)",
     "GDBMiner (2025, бинарники)",
     "Attributed grammars (2025)"])

# bottom row
box(2, 20, 30, 22, C["nooracle"], "Без oracle, из сырых данных",
    ["LearnPADS / LearnPADS++",
     "(SIGMOD 2008 / PADL 2012):",
     "MDL-скоринг, токенизация,",
     "структурная индукция records;",
     "token ambiguity problem"])
box(35, 20, 30, 22, C["proto"], "Protocol reverse engineering",
    ["Discoverer (USENIX 2007)",
     "Netzob (L*, active)",
     "ReverX, PRISMA, Prospex;",
     "шаблоны/FSM, не исполняемые",
     "CFG с полями и spans"])
box(68, 20, 30, 22, C["log"], "Log template mining / log parsing",
    ["Drain, Spell, IPLoM, Logram;",
     "LLM-парсеры: LILAC, LogBatcher,",
     "LLMParser; шаблон ≠ грамматика,",
     "нет spans / вложенности / движка"])

# arrows into center
arrowprops = dict(arrowstyle="-|>", color="#555555", lw=1.1)
ax.annotate("", xy=(40, 57.5), xytext=(30, 63), arrowprops=arrowprops)
ax.annotate("", xy=(60, 57.5), xytext=(72, 63), arrowprops=arrowprops)
ax.annotate("", xy=(40, 44.5), xytext=(28, 42.5), arrowprops=arrowprops)
ax.annotate("", xy=(52, 43.5), xytext=(50, 42.5), arrowprops=arrowprops)
ax.annotate("", xy=(62, 44.5), xytext=(76, 42.5), arrowprops=arrowprops)

ax.set_title("Карта области: кто и из каких данных выводит грамматику входа",
             fontsize=11, fontweight="bold", pad=10)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig1_taxonomy.png"), bbox_inches="tight")
plt.close(fig)

# ============================================================
# Figure 2: capability matrix heatmap
# ============================================================
systems = ["GLADE", "Arvada", "TreeVada", "Kedavra", "NatGI", "REINAM",
           "Mimid", "AUTOGRAM", "STALAGMITE", "LearnPADS", "SynPeg",
           "HyGenar", "Discoverer", "Netzob", "Drain/LLM-log"]
cols = ["Без\noracle", "Только\nпозитивы", "CFG+", "Рекурсия/\nвложенность",
        "Дерево\nразбора", "Точные\nspans", "Композиция/\nreuse", "Active\nlearning",
        "LLM\n(гипотезы)", "Детерминир.\nпроверка"]
# values: 0 = no, 1 = partial, 2 = yes
M = np.array([
    [0, 2, 2, 1, 2, 0, 0, 2, 0, 2],   # GLADE
    [0, 2, 2, 2, 2, 0, 0, 2, 0, 2],   # Arvada
    [0, 2, 2, 2, 2, 0, 0, 2, 0, 2],   # TreeVada
    [0, 2, 2, 2, 2, 0, 0, 2, 0, 2],   # Kedavra
    [0, 2, 2, 2, 2, 0, 0, 2, 2, 2],   # NatGI
    [0, 2, 2, 1, 2, 0, 0, 2, 0, 2],   # REINAM
    [0, 2, 2, 2, 2, 2, 0, 2, 0, 2],   # Mimid (white-box)
    [0, 2, 2, 1, 2, 2, 0, 1, 0, 2],   # AUTOGRAM
    [1, 0, 2, 2, 2, 1, 0, 0, 0, 2],   # STALAGMITE (no samples needed, needs program)
    [2, 2, 1, 1, 2, 1, 0, 0, 0, 2],   # LearnPADS
    [2, 1, 2, 1, 1, 2, 0, 0, 0, 2],   # SynPeg
    [2, 1, 2, 1, 1, 0, 0, 1, 2, 2],   # HyGenar
    [2, 2, 1, 1, 1, 1, 0, 0, 0, 2],   # Discoverer
    [2, 2, 1, 1, 1, 1, 0, 2, 0, 2],   # Netzob
    [2, 2, 0, 0, 0, 0, 0, 0, 1, 1],   # Drain/LLM log parsing
])

fig, ax = plt.subplots(figsize=(11, 6.4))
cmap = matplotlib.colors.ListedColormap(["#E8E8E8", "#F4C97A", "#4C72B0"])
im = ax.imshow(M, cmap=cmap, aspect="auto", vmin=0, vmax=2)
ax.set_xticks(range(len(cols)))
ax.set_xticklabels(cols, fontsize=8)
ax.set_yticks(range(len(systems)))
ax.set_yticklabels(systems, fontsize=8.5)
for i in range(M.shape[0]):
    for j in range(M.shape[1]):
        v = M[i, j]
        txt = {0: "—", 1: "~", 2: "✓"}[v]
        color = "#666666" if v == 0 else ("#7A5B18" if v == 1 else "white")
        ax.text(j, i, txt, ha="center", va="center", fontsize=9,
                color=color, fontweight="bold")
ax.set_xticks(np.arange(-0.5, len(cols), 1), minor=True)
ax.set_yticks(np.arange(-0.5, len(systems), 1), minor=True)
ax.grid(which="minor", color="white", linewidth=1.2)
ax.tick_params(which="minor", length=0)
ax.set_title("Матрица возможностей близких систем (✓ да / ~ частично / — нет)\n"
             "по данным первоисточников; белая строка STALAGMITE — нужен код программы, а не примеры",
             fontsize=10, fontweight="bold", pad=10)
legend = [mpatches.Patch(color="#4C72B0", label="да"),
          mpatches.Patch(color="#F4C97A", label="частично"),
          mpatches.Patch(color="#E8E8E8", label="нет")]
ax.legend(handles=legend, loc="upper left", bbox_to_anchor=(1.01, 1.0), frameon=False)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig2_matrix.png"), bbox_inches="tight")
plt.close(fig)

# ============================================================
# Figure 3: two evidence charts side by side
# ============================================================
fig, (a1, a2) = plt.subplots(1, 2, figsize=(11, 4.2))

# (a) NatGI vs baselines, F1 on large languages (from NatGI paper, RQ1)
labels = ["LLM barebone\n(zero-shot)", "TreeVada", "Kedavra", "NatGI"]
vals = [0.05, 0.32, 0.0, 0.57]  # Kedavra: fails/timeouts on c/lua/mysql → 0 effective
cols3 = ["#B0B0B0", "#55A868", "#C44E52", "#4C72B0"]
bars = a1.bar(labels, vals, color=cols3, width=0.62)
for b, v in zip(bars, vals):
    if v == 0.0:
        a1.text(b.get_x() + b.get_width()/2, 0.015, "timeout\n24 h", ha="center",
                va="bottom", fontsize=7.5, color="#C44E52", fontweight="bold")
    else:
        a1.text(b.get_x() + b.get_width()/2, v + 0.012, f"{v:.2f}", ha="center",
                fontsize=9, fontweight="bold")
a1.set_ylim(0, 0.7)
a1.set_ylabel("F1 (avg, большие языки: c, lua, mysql)")
a1.set_title("NatGI: LLM-гибрид vs baselines (large languages)", fontsize=9.5, fontweight="bold")
a1.spines[["top", "right"]].set_visible(False)

# (b) k-path depth: Arvada Tiny-C precision drop (Bettscheider & Zeller, ICSE 2026)
k = [1, 5]
p = [75, 46]
a2.plot(k, p, "o-", color="#C44E52", lw=2, markersize=7)
for xi, yi in zip(k, p):
    a2.annotate(f"{yi}%", (xi, yi), textcoords="offset points", xytext=(0, 9),
                ha="center", fontsize=9.5, fontweight="bold", color="#C44E52")
a2.axhline(73, color="#888888", ls="--", lw=1)
a2.text(4.1, 74.5, "заявлено авторами\nArvada (73%)", fontsize=7.5, color="#666666")
a2.set_xlabel("глубина k-path покрытия (k)")
a2.set_ylabel("Precision, %")
a2.set_title("Деградация качества при глубокой проверке\n(Arvada, Tiny-C; ICSE 2026)", fontsize=9.5, fontweight="bold")
a2.set_ylim(30, 90)
a2.set_xticks([1, 2, 3, 4, 5])
a2.spines[["top", "right"]].set_visible(False)

fig.suptitle("Отрицательные и калибровочные результаты, меняющие ожидания от архитектуры",
             fontsize=10.5, fontweight="bold", y=1.02)
fig.tight_layout()
fig.savefig(os.path.join(OUT, "fig3_evidence.png"), bbox_inches="tight")
plt.close(fig)

print("figures written:", os.listdir(OUT))
