"""Four-flows swimlane diagram for Section 2.2 (outputs/figD4_four_flows.png)."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

stages = ["Farmer", "Cooperative", "Exporter /\nport", "Ocean\nshipping", "CocoaCo\nplant", "DC", "Retailer /\nconsumer"]
lanes = [
    ("Material flow", "#1f4e79", "right", "beans (fermented, dried, bagged)  ->  semi-finished cocoa  ->  chocolate"),
    ("Money flow", "#548235", "left", "retail sales  ->  CocoaCo payments, freight, duty  ->  export price + LID US$400/t  ->  farm-gate price"),
    ("Information flow", "#c55a11", "both", "orders and forecasts upstream;  plot GPS, certificates, sensor and tracking data downstream"),
    ("Ownership flow", "#7030a0", "right", "title passes at each sale: farmer -> cooperative -> exporter -> CocoaCo (FOB/CIF) -> retailer"),
]
fig, ax = plt.subplots(figsize=(11, 6.2)); ax.set_xlim(0, 16); ax.set_ylim(0, 9.4); ax.axis("off")
xs = [2.3 + i * 2.0 for i in range(len(stages))]
for x, s in zip(xs, stages):
    ax.add_patch(FancyBboxPatch((x - 0.8, 7.7), 1.6, 1.0, boxstyle="round,pad=0.02,rounding_size=0.08", fc="#dbe5f1", ec="#1f4e79", lw=1.2))
    ax.text(x, 8.2, s, ha="center", va="center", fontsize=8.5, fontweight="bold")
for k, (name, col, d, note) in enumerate(lanes):
    y = 6.4 - k * 1.75
    ax.add_patch(plt.Rectangle((0.2, y - 0.75), 15.6, 1.5, color=col, alpha=0.08))
    ax.text(0.35, y + 0.35, name, fontsize=9.5, fontweight="bold", color=col, va="center")
    for i in range(len(xs) - 1):
        a, b = xs[i] + 0.15, xs[i + 1] - 0.15
        style = "<|-|>" if d == "both" else "-|>"
        if d == "left": a, b = b, a
        ax.add_patch(FancyArrowPatch((a, y), (b, y), arrowstyle=style, mutation_scale=13, color=col, lw=2))
        if name.startswith("Ownership") and i in (0, 1, 2, 5):
            ax.plot((xs[i] + xs[i + 1]) / 2, y + 0.3, marker="D", color=col, ms=6)
    ax.text(8.6, y - 0.47, note, ha="center", fontsize=7.8, color="#333333", style="italic")
    for x in xs:
        ax.plot(x, y, "o", color="white", mec=col, ms=7, zorder=3)
ax.text(8, 0.1, "Material and ownership move downstream, money moves upstream, information moves both ways.", ha="center", fontsize=8.5, color="#404040")
fig.tight_layout(); fig.savefig("outputs/figD4_four_flows.png", dpi=200)
