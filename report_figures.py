"""
Conceptual diagrams and the security cost / residual-risk analysis for the report.
Run after cocoa_network_model.py:  python report_figures.py
"""
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from matplotlib.patches import FancyArrowPatch, FancyBboxPatch

import cocoa_network_model as M

OUT = M.OUT
NAVY, ORANGE, GREEN, OLIVE, PURPLE, GREY = M.C
LIGHT = {"navy": "#dbe5f1", "orange": "#fbe5d6", "green": "#e2efda", "grey": "#f2f2f2", "purple": "#e8dff2"}


def box(ax, x, y, w, h, title, body="", fc="#dbe5f1", ec=NAVY, fs=8.5, bfs=7):
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.02,rounding_size=0.08",
                                fc=fc, ec=ec, lw=1.2))
    ax.text(x + w / 2, y + h - 0.13, title, ha="center", va="top", fontsize=fs, fontweight="bold", color="#1a1a1a")
    if body:
        ax.text(x + w / 2, y + h - 0.2 - 0.3 * (title.count(chr(10)) + 1), body, ha="center", va="top", fontsize=bfs, color="#333333", linespacing=1.25)


def arrow(ax, x1, y1, x2, y2, color=NAVY, ls="-", lw=1.6, style="-|>", rad=0.0):
    ax.add_patch(FancyArrowPatch((x1, y1), (x2, y2), arrowstyle=style, mutation_scale=12, color=color,
                                 lw=lw, linestyle=ls, connectionstyle=f"arc3,rad={rad}"))


def canvas(w, h, xlim, ylim):
    fig, ax = plt.subplots(figsize=(w, h))
    ax.set_xlim(*xlim); ax.set_ylim(*ylim); ax.axis("off")
    return fig, ax


# ---------------------------------------------------------------------------
# D1. End-to-end network with the four flows
# ---------------------------------------------------------------------------
def network_diagram():
    fig, ax = canvas(11, 5.6, (0, 16), (0, 8))
    stages = [
        ("Farms", "5-6 million\nsmallholders\nCIV, GHA, NGA,\nCMR, ECU"),
        ("Cooperatives &\nbuying centres", "collect, ferment,\ndry, bag beans"),
        ("Exporters &\nports", "Abidjan, Tema,\nLagos, Douala,\nGuayaquil"),
        ("Ocean\nfreight", "Cape / Suez /\nPanama routing;\nslow steaming"),
        ("Chocolate\nplants", "Netherlands 80 kt\nIndia 15 kt\n(+30 kt option)"),
        ("Distribution", "EU local DCs;\nIndia metro DCs;\nJebel Ali DC (opt.)"),
        ("Markets", "EU 60 kt\nIndia 25 kt\nGCC 10 kt"),
    ]
    xs = [0.2 + i * 2.28 for i in range(len(stages))]
    w, h, y = 1.7, 2.3, 3.6
    for i, (t, b) in enumerate(stages):
        fc = LIGHT["orange"] if i in (0, 1, 2) else LIGHT["navy"] if i in (4, 5) else LIGHT["grey"] if i == 3 else LIGHT["green"]
        box(ax, xs[i], y, w, h, t, b, fc=fc)
    # origin grinder option
    box(ax, xs[3] - 0.4, 0.9, w + 0.8, 1.35, "Origin grinder (option)", "Abidjan: liquor, butter,\npowder (EU duty-free, EPA)",
        fc=LIGHT["purple"], ec=PURPLE, fs=8, bfs=6.8)
    arrow(ax, xs[2] + w / 2, y, xs[3] + 0.2, 2.25, color=PURPLE, lw=1.2)
    arrow(ax, xs[3] + w - 0.1, 2.25, xs[4] + w / 2, y, color=PURPLE, lw=1.2)
    for i in range(len(stages) - 1):
        a, b = xs[i] + w, xs[i + 1]
        arrow(ax, a + 0.02, y + 1.55, b - 0.02, y + 1.55, color=NAVY, lw=2)            # material
        arrow(ax, b - 0.02, y + 0.95, a + 0.02, y + 0.95, color=GREEN, ls="--", lw=1.4)  # money
        arrow(ax, a + 0.02, y + 0.4, b - 0.02, y + 0.4, color=ORANGE, ls=":", lw=1.6, style="<|-|>")  # information
    # ownership changes
    for i, lbl in [(0, "sale"), (1, "sale"), (2, "FOB/CIF\ntransfer"), (5, "sale")]:
        xm = xs[i] + w + (xs[i + 1] - xs[i] - w) / 2
        ax.plot(xm, y + 2.55, marker="D", color=PURPLE, ms=7)
        ax.text(xm, y + 2.75, lbl, ha="center", va="bottom", fontsize=6.5, color=PURPLE)
    # legend
    for k, (lbl, col, ls, mk) in enumerate([("Material flow (beans -> chocolate)", NAVY, "-", None),
                                             ("Money flow (payments, LID US$400/t, duty, freight)", GREEN, "--", None),
                                             ("Information flow (forecasts, plot GPS, certificates, tracking)", ORANGE, ":", None),
                                             ("Ownership change", PURPLE, "", "D")]):
        x0, ly = 0.3 + (k % 2) * 8.0, 7.65 - (k // 2) * 0.45
        if mk:
            ax.plot(x0 + 0.25, ly, marker=mk, color=col, ms=7)
        else:
            ax.plot([x0, x0 + 0.5], [ly, ly], color=col, ls=ls, lw=2)
        ax.text(x0 + 0.65, ly, lbl, va="center", fontsize=7)
    ax.text(8, 0.25, "Unit 1: the four flows of the cocoa-chocolate supply chain (CocoaCo network, tonnes bean-equivalent/yr)",
            ha="center", fontsize=8, style="italic", color="#404040")
    M._save(fig, "figD1_network_flows.png")


# ---------------------------------------------------------------------------
# D2. Analytics workflow
# ---------------------------------------------------------------------------
def workflow_diagram():
    fig, ax = canvas(11, 4.6, (0, 16), (0, 6.6))
    steps = [
        ("1. Public data", "ICCO production\nUN Comtrade imports\nIMF price (FRED)\nDrewry freight\nIndia & EU tariffs\nGLEC, OSRM, Census", LIGHT["grey"], GREY),
        ("2. Descriptive", "Origin concentration\nPrice volatility\nImport origins\nCost structure", LIGHT["navy"], NAVY),
        ("3. Predictive", "5 scenarios sized\nfrom real events:\ncrop shock, Red Sea,\ncombined, carbon", LIGHT["orange"], ORANGE),
        ("4. Prescriptive", "2-stage stochastic\nMILP (PuLP/CBC)\nKraljic matrix\nRoute optimisation\n(sea + India CVRP)", LIGHT["green"], GREEN),
        ("5. Test & tune", "66 validation checks\nOut-of-sample by\nscenario\nForward-cover sweep\nTornado sensitivity", LIGHT["purple"], PURPLE),
        ("6. Decide", "Flexible strategy\nSecurity layers\nRoadmap & KPIs", "#fff2cc", OLIVE),
    ]
    w, h, y = 2.2, 2.6, 1.9
    xs = [0.25 + i * 2.62 for i in range(len(steps))]
    for x, (t, b, fc, ec) in zip(xs, steps):
        box(ax, x, y, w, h, t, b, fc=fc, ec=ec, fs=9, bfs=7.2)
    for i in range(len(xs) - 1):
        arrow(ax, xs[i] + w + 0.02, y + h / 2, xs[i + 1] - 0.02, y + h / 2, color="#404040", lw=1.8)
    # feedback loop
    arrow(ax, xs[4] + w / 2, y - 0.05, xs[3] + w / 2, y - 0.05, color=PURPLE, ls="--", lw=1.3, rad=-0.45)
    ax.text((xs[3] + xs[4]) / 2 + w / 2, 0.25, "fix & re-solve (e.g. over-contracting bug found in testing)",
            ha="center", fontsize=7, color=PURPLE)
    for x, lbl in [(xs[1], "What happened?"), (xs[2], "What could happen?"), (xs[3], "What should we do?")]:
        ax.text(x + w / 2, y + h + 0.3, lbl, ha="center", fontsize=8, style="italic", color="#404040")
    ax.text(8, 6.3, "Analytics workflow: from public data to a tested recommendation", ha="center",
            fontsize=11, fontweight="bold")
    M._save(fig, "figD2_analytics_workflow.png")


# ---------------------------------------------------------------------------
# D3. Security & traceability architecture
# ---------------------------------------------------------------------------
def security_diagram():
    fig, ax = canvas(11, 6.6, (0, 16), (0, 10))
    nodes = ["Farm plot", "Cooperative /\nbuying centre", "Up-country\nwarehouse", "Exporter /\nport", "Ocean\ntransit",
             "Plant\n(NL / India)", "DC / market"]
    xs = [1.9 + i * 2.0 for i in range(len(nodes))]
    w = 1.75
    for x, n in zip(xs, nodes):
        box(ax, x, 6.6, w, 0.95, n, fc=LIGHT["navy"], fs=7.5)
    for i in range(len(xs) - 1):
        arrow(ax, xs[i] + w + 0.02, 7.07, xs[i + 1] - 0.02, 7.07, color=NAVY, lw=1.6)
    rows = [
        ("Technology\n(IoT, RFID,\nGPS, satellite)", LIGHT["orange"], ORANGE,
         ["GPS plot\npolygon;\nsatellite\nalerts", "Farmer ID;\nbag barcode\n/ RFID", "Humidity &\ntemp\nsensors", "GPS\ne-seal on\ncontainer",
          "AIS vessel\ntracking;\nIoT logger", "RFID intake\nscan; mass\nbalance", "Reefer temp\nlogger;\nlot barcode"]),
        ("Ledger\n(blockchain)", LIGHT["green"], GREEN,
         ["plot ID", "purchase", "stock in/out", "export docs", "B/L, seals", "receipt", "sale"]),
        ("Audit\nprotocols", LIGHT["purple"], PURPLE,
         ["CLMRS;\nRainforest\nAlliance", "CLMRS;\nRA audit", "Unannounced\nchecks", "SMETA;\nAEO / C-TPAT", "ISO 28000",
          "ISO 28000;\nISO 27001", "SMETA;\nAEO"]),
    ]
    ys = [4.75, 3.35, 1.7]
    for (lbl, fc, ec, cells), yy in zip(rows, ys):
        ax.text(0.85, yy + 0.55, lbl, ha="center", va="center", fontsize=7.5, fontweight="bold", color=ec)
        hh = 1.25 if lbl.startswith("Tech") else 0.75 if lbl.startswith("Ledger") else 1.15
        for x, c in zip(xs, cells):
            ax.add_patch(FancyBboxPatch((x, yy), w, hh, boxstyle="round,pad=0.02,rounding_size=0.06", fc=fc, ec=ec, lw=0.9))
            ax.text(x + w / 2, yy + hh / 2, c, ha="center", va="center", fontsize=6.4, linespacing=1.15)
    # ledger chain line
    for i in range(len(xs) - 1):
        arrow(ax, xs[i] + w, 3.72, xs[i + 1], 3.72, color=GREEN, lw=1.0, style="-")
    # control tower
    box(ax, 4.0, 8.35, 8.0, 0.95, "Control tower + digital twin",
        "real-time lot, vessel & alert view  |  EUDR due-diligence statements  |  re-plans flows with the network model",
        fc="#fff2cc", ec=OLIVE, fs=9, bfs=7)
    for x in xs:
        arrow(ax, x + w / 2, 7.58, 8.0 + (x + w / 2 - 8.0) * 0.45, 8.33, color=OLIVE, lw=0.8, ls=":")
    ax.text(8, 0.55, "Technology gives visibility  ->  ledger makes records tamper-evident  ->  audits verify what data cannot",
            ha="center", fontsize=8, style="italic", color="#404040")
    M._save(fig, "figD3_security_architecture.png")


# ---------------------------------------------------------------------------
# Security measures: indicative cost, feasibility, owner, KPI
# ---------------------------------------------------------------------------
SECURITY = [  # measure, risks, low US$/t, high US$/t, cost basis, feasibility, owner, KPI
    ("Plot GPS mapping + satellite deforestation alerts", "R4", 5, 15, "A", "Medium: field teams must reach every smallholder plot",
     "Sourcing / sustainability", "% EU-bound tonnes linked to verified plots (target 100%)"),
    ("Permissioned blockchain ledger of custody events", "R4, R8", 2, 8, "A", "Medium: needs exporters and cooperatives to join (TradeLens lesson)",
     "Procurement + IT", "% tonnes with complete event chain; mass-balance exceptions"),
    ("IoT GPS e-seals + humidity/temperature sensors", "R6, R7", 1, 3, "A", "High: off-the-shelf, per-trip rental",
     "Logistics", "Seal-breach alerts closed < 24 h; mould claims per 1,000 t"),
    ("RFID / barcode bag and pallet tagging", "R6, R8", 0.3, 1, "A", "High at exporter; low at farm gate",
     "Warehouse ops", "Scan compliance at each handover (%)"),
    ("Rainforest Alliance certification (Sustainability Differential)", "R4, R5", 70, 90, "S",
     "High: established in CIV and Ghana", "Sourcing", "% certified volume; differential paid to farmers"),
    ("CLMRS in sourcing communities", "R5", 10, 30, "A", "Medium: needs local partners, multi-year",
     "Sustainability", "% households covered; % identified children remediated"),
    ("SMETA + ISO 28000 + AEO / C-TPAT audits", "R5, R6", 0.5, 2, "A", "High: standard audit schemes",
     "Compliance / security", "Audit coverage of tier-1 sites; open non-conformities"),
    ("ISO 27001 + cyber controls", "R9", 1, 3, "A", "High", "IT / CISO", "Patch latency; recovery-time tests passed"),
    ("Control tower + digital twin", "R1, R3, R10", 10, 20, "A", "Medium: data integration effort",
     "Supply-chain planning", "Time from alert to re-plan; TTR < TTS on top nodes"),
]

# likelihood/impact before -> after controls (analyst assessment)
RESIDUAL = {"R1": (4, 3), "R2": (5, 2), "R3": (3, 2), "R4": (2, 5), "R5": (3, 4), "R6": (2, 2), "R7": (2, 2),
            "R8": (2, 3), "R9": (2, 3), "R10": (3, 2), "R11": (2, 2), "R12": (4, 1)}


def security_tables():
    df = pd.DataFrame(SECURITY, columns=["measure", "risks", "low_usd_t", "high_usd_t", "cost_basis", "feasibility", "owner", "kpi"])
    df.to_csv(os.path.join(OUT, "security_measures.csv"), index=False)
    risks = M.risk_register()
    risks["res_likelihood"] = risks.id.map(lambda r: RESIDUAL[r][0])
    risks["res_impact"] = risks.id.map(lambda r: RESIDUAL[r][1])
    risks["res_score"] = risks.res_likelihood * risks.res_impact
    risks.to_csv(os.path.join(OUT, "risk_register_residual.csv"), index=False)

    fig, axes = plt.subplots(1, 2, figsize=(10.5, 4.8))
    for ax, (lc, ic, title) in zip(axes, [("likelihood", "impact", "Inherent risk (before controls)"),
                                          ("res_likelihood", "res_impact", "Residual risk (after controls)")]):
        for li in range(1, 6):
            for im in range(1, 6):
                s = li * im
                ax.add_patch(plt.Rectangle((im - 0.5, li - 0.5), 1, 1, alpha=0.45,
                                           color="#c00000" if s >= 15 else "#ed7d31" if s >= 10 else "#ffd966" if s >= 5 else "#a9d18e"))
        placed = {}
        for _, r in risks.iterrows():
            key = (r[ic], r[lc]); n = placed.get(key, 0); placed[key] = n + 1
            ax.text(r[ic] - 0.4 + (n % 3) * 0.27, r[lc] + 0.22 - (n // 3) * 0.3, r.id, fontsize=7.5, fontweight="bold")
        ax.set_xlim(0.5, 5.5); ax.set_ylim(0.5, 5.5); ax.set_xticks(range(1, 6)); ax.set_yticks(range(1, 6))
        ax.set_xlabel("Impact (1-5)"); ax.set_ylabel("Likelihood (1-5)")
        M._style(ax, title)
    M._save(fig, "fig14_residual_risk.png")
    return df, risks


if __name__ == "__main__":
    network_diagram(); workflow_diagram(); security_diagram()
    d, r = security_tables()
    print(d[["measure", "low_usd_t", "high_usd_t"]], "\nTotal US$/t:", d.low_usd_t.sum(), "-", d.high_usd_t.sum())
    print(r[["id", "score", "res_score"]].to_string(index=False))
