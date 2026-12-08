"""Three evaluation figures for the deck (docs/eval/figures/*.png). No model calls.

python -m src.eval.deck_figures        (needs matplotlib: pip install matplotlib; not in requirements.txt)

Numbers are copied from docs/eval_summary.md (our backtest, sections 1 and 2) and from Jack's card
test (docs/card_backtest_results.md, sections 2 and 5); update both places together.
"""
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

OUT = Path("docs/eval/figures")
BLUE, ORANGE, GRAY, LIGHT = "#257de0", "#f47230", "#9a9a9a", "#c8c8c8"
TEXT, TEXT2 = "#191919", "#666666"
TIER = {"Fits the framework": "#1a5fb4", "Worth watching": "#5e9fe8", "Does not fit": "#b9d4f5"}

plt.rcParams.update({"font.family": "DejaVu Sans", "font.size": 11, "text.color": TEXT,
                     "axes.labelcolor": TEXT2, "xtick.color": TEXT2, "ytick.color": TEXT2,
                     "axes.edgecolor": LIGHT, "axes.spines.top": False, "axes.spines.right": False})


def _finish(fig, ax, name, title, sub):
    fig.text(0.01, 0.97, title, fontsize=14, fontweight="bold", va="top")
    fig.text(0.01, 0.905, sub, fontsize=10, color=TEXT2, va="top")
    fig.tight_layout(rect=(0, 0, 1, 0.86))
    fig.savefig(OUT / name, dpi=200)
    plt.close(fig)


def ic():
    rows = [("Munger lens", 0.21, BLUE), ("Duan lens", 0.20, BLUE), ("Buffett lens", 0.18, BLUE),
            ("Formula only (no Claude judgement)", 0.11, GRAY), ("Low volatility, 60 days", 0.31, LIGHT),
            ("Momentum, 12-1 months", -0.10, LIGHT)]
    fig, ax = plt.subplots(figsize=(8, 4.2))
    y = range(len(rows))[::-1]
    ax.barh(list(y), [r[1] for r in rows], color=[r[2] for r in rows], height=0.6)
    ax.set_yticks(list(y), [r[0] for r in rows])
    for yi, (_, v, _) in zip(y, rows):
        ax.text(v + (0.008 if v >= 0 else -0.008), yi, f"{v:+.2f}", va="center",
                ha="left" if v >= 0 else "right", fontsize=10)
    ax.axvline(0, color=TEXT2, lw=0.8)
    ax.set_xlim(-0.2, 0.38)
    ax.set_xlabel("IC with the next 4 weeks' excess return (within sector)")
    ax.grid(axis="x", color="#eeeeee"); ax.set_axisbelow(True)
    _finish(fig, ax, "ic_within_sector.png", "Claude's judgement lifts the signal from 0.11 to about 0.20",
            "5 dates, Jul to Oct 2026, 24 stocks, mean of 3 runs. Grey: reference signals. Not significant (t 1.3 to 1.5).")


def tiers():
    data = {"Munger": [3.7, 2.0, -3.3], "Duan": [2.7, 2.4, -4.2], "Buffett": [1.1, 2.8, -1.4]}
    n = {"Munger": [13, 57, 50], "Duan": [18, 57, 45], "Buffett": [8, 36, 76]}
    fig, ax = plt.subplots(figsize=(8, 4.2))
    w = 0.26
    for k, (tier, col) in enumerate(TIER.items()):
        xs = [i + (k - 1) * w for i in range(3)]
        vals = [v[k] for v in data.values()]
        ax.bar(xs, vals, width=w - 0.03, color=col, label=tier)
        for x, v, nn in zip(xs, vals, [m[k] for m in n.values()]):
            ax.text(x, v + (0.15 if v >= 0 else -0.15), f"{v:+.1f}%\nn {nn}", ha="center",
                    va="bottom" if v >= 0 else "top", fontsize=8.5, color=TEXT)
    ax.set_xticks(range(3), [f"{k} lens" for k in data])
    ax.axhline(0, color=TEXT2, lw=0.8)
    ax.set_ylim(-6, 6)
    ax.set_ylabel("Mean 4-week return vs the 24-stock average")
    ax.legend(frameon=False, ncol=3, loc="upper center", bbox_to_anchor=(0.5, -0.1), fontsize=10)
    ax.grid(axis="y", color="#eeeeee"); ax.set_axisbelow(True)
    _finish(fig, ax, "tier_returns.png", "Munger and Duan tiers are in order: fit > watch > no",
            "Buffett puts 30% on valuation, which has no 4-week signal; its fit tier has only 8 cases.")


def cards():
    fig, (a, b) = plt.subplots(1, 2, figsize=(11, 4.6), gridspec_kw={"width_ratios": [1, 1.3]})
    hz = ["3 months", "6 months"]
    for k, (lab, vals, col) in enumerate([("Without cards", [-0.065, -0.036], GRAY),
                                           ("With cards", [-0.066, -0.061], BLUE)]):
        xs = [i + (k - 0.5) * 0.36 for i in range(2)]
        a.bar(xs, vals, width=0.33, color=col, label=lab)
        for x, v in zip(xs, vals):
            a.text(x, v - 0.004, f"{v:+.3f}", ha="center", va="top", fontsize=9)
    a.set_xticks(range(2), hz); a.axhline(0, color=TEXT2, lw=0.8); a.set_ylim(-0.1, 0.02)
    a.set_ylabel("IC, within sector")
    a.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.5, -0.36), ncol=2, fontsize=10)
    a.set_title("Returns: no difference", loc="left", fontsize=12, fontweight="bold")

    subs = ["Moat", "Management", "Risk", "Understandability"]
    between, within = [0.21, 0.20, 0.20, 0.19], [0.05, 0.11, 0.15, 0.17]
    change = ["-0.17", "+0.14", "+0.09", "-0.13"]
    y = list(range(4))[::-1]
    for k, (lab, vals, col) in enumerate([("With vs without cards", between, BLUE),
                                           ("Two runs of the same input", within, GRAY)]):
        ys = [v + (0.5 - k) * 0.36 for v in y]
        b.barh(ys, vals, height=0.33, color=col, label=lab)
        for yy, v in zip(ys, vals):
            b.text(v + 0.004, yy, f"{v:.2f}", va="center", fontsize=9)
    b.set_yticks(y, [f"{s_} (mean {c})" for s_, c in zip(subs, change)])
    b.set_xlim(0, 0.26); b.set_xlabel("Mean absolute score difference (1 to 5 scale)")
    b.legend(frameon=False, loc="lower center", bbox_to_anchor=(0.3, -0.42), ncol=2, fontsize=9)
    b.set_title("Scores: a shift beyond noise", loc="left", fontsize=12, fontweight="bold")
    fig.suptitle("What the principle cards change (Jack's test: 24 stocks, 7 dates, 2025-26)",
                 x=0.01, ha="left", fontsize=14, fontweight="bold")
    fig.text(0.01, 0.9, "Lower moat for commodity businesses (LEU, CCJ, MU); higher management for strong "
             "allocators (NVDA, TSM, MCO); vetoes up about 60%.", fontsize=10, color=TEXT2)
    fig.tight_layout(rect=(0, 0, 1, 0.9))
    fig.savefig(OUT / "cards_effect.png", dpi=200)
    plt.close(fig)


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    ic(); tiers(); cards()
    print("wrote", *sorted(p.name for p in OUT.glob("*.png")))
