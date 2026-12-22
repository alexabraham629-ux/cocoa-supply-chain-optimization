"""
Two syllabus extensions to the cocoa supply-chain model:
  1. Kraljic purchasing-portfolio matrix (Unit 2: supplier segmentation)
  2. Route optimisation (Unit 3): (a) ocean route choice through/around chokepoints,
     (b) cost-optimal sailing speed, (c) India distribution vehicle-routing problem (exact MILP).

Run after cocoa_network_model.py:  python kraljic_and_routes.py
"""
import json
import math
import os
import time
import urllib.request

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pulp
import searoute as sr

import cocoa_network_model as M

OUT, DATA = M.OUT, M.DATA
C = M.C

# ==========================================================================
# 1. KRALJIC MATRIX
# ==========================================================================
# Scores 1-5. Profit impact = share of material spend / effect on margin & quality.
# Supply risk = supplier concentration, volatility, substitutes, regulation.
# Each score carries its evidence; scores are an analyst assessment.
KRALJIC = [
    ("Cocoa beans", 5.0, 4.8, "~75% of landed cost in the model; CIV+GHA ~49% of world crop; CIV -25%/GHA -31% in 2023/24; EUDR"),
    ("Cocoa butter (top-up)", 3.8, 4.2, "Made from the same beans; tracks bean price; few large grinders"),
    ("Milk powder", 3.6, 2.2, "Large recipe share; many dairy suppliers in EU and India"),
    ("Sugar", 3.2, 1.8, "Large volume, low price; many suppliers; India a top producer"),
    ("Packaging (film, cartons)", 2.8, 1.8, "Many converters; standard specifications"),
    ("Hazelnuts", 2.0, 4.0, "Used in filled lines; production concentrated in Turkey"),
    ("Natural vanilla", 1.2, 4.6, "Tiny spend; supply concentrated in Madagascar, cyclone-exposed"),
    ("Reefer & ocean freight capacity", 2.2, 3.4, "~3% of cost; Red Sea diversions tightened capacity in 2024"),
    ("Lecithin (emulsifier)", 1.0, 1.8, "Small spend; soy/sunflower sources widely available"),
    ("MRO & indirect", 1.0, 1.2, "Standard items, many suppliers"),
]
QUAD = {  # (impact high?, risk high?) -> quadrant, strategy
    (True, True): ("Strategic", "Partnership: long-term contracts, joint sustainability programmes, multi-origin"),
    (True, False): ("Leverage", "Competitive tendering, volume bundling, e-auctions"),
    (False, True): ("Bottleneck", "Secure supply: safety stock, qualify alternates, reformulate"),
    (False, False): ("Non-critical", "Simplify: catalogue buying, automate, consolidate suppliers"),
}


def kraljic():
    df = pd.DataFrame(KRALJIC, columns=["category", "profit_impact", "supply_risk", "evidence"])
    df["quadrant"] = [QUAD[(i >= 3, r >= 3)][0] for i, r in zip(df.profit_impact, df.supply_risk)]
    df["strategy"] = [QUAD[(i >= 3, r >= 3)][1] for i, r in zip(df.profit_impact, df.supply_risk)]
    df.to_csv(os.path.join(OUT, "kraljic_matrix.csv"), index=False)

    fig, ax = plt.subplots(figsize=(7.5, 6))
    for (x0, y0), name, col in [((0.5, 3), "BOTTLENECK", "#ffd966"), ((3, 3), "STRATEGIC", "#f4b183"),
                                ((0.5, 0.5), "NON-CRITICAL", "#c5e0b4"), ((3, 0.5), "LEVERAGE", "#bdd7ee")]:
        ax.add_patch(plt.Rectangle((x0, y0), 2.5, 2.5, color=col, alpha=0.5))
        ax.text(x0 + 0.08, y0 + 2.35, name, fontsize=9, fontweight="bold", color="#404040")
    offs = {"Cocoa butter (top-up)": (-10, -14), "Sugar": (6, -12), "Packaging (film, cartons)": (-8, 8),
            "MRO & indirect": (6, -10), "Lecithin (emulsifier)": (6, 4)}
    for _, r in df.iterrows():
        ax.scatter(r.profit_impact, r.supply_risk, s=70, color=C[0], zorder=3)
        ax.annotate(r.category, (r.profit_impact, r.supply_risk), xytext=offs.get(r.category, (6, 4)),
                    textcoords="offset points", fontsize=8, ha="right" if offs.get(r.category, (6, 4))[0] < 0 else "left")
    ax.set_xlim(0.5, 5.5); ax.set_ylim(0.5, 5.5)
    ax.set_xlabel("Profit impact (1-5)"); ax.set_ylabel("Supply risk (1-5)")
    M._style(ax, "Kraljic matrix: CocoaCo's purchase categories")
    M._save(fig, "fig11_kraljic.png")
    return df


# ==========================================================================
# 2a. OCEAN ROUTE CHOICE (shortest path on the maritime network)
# ==========================================================================
ROUTE_OPTIONS = {  # label -> chokepoints closed
    "Shortest (all canals open)": ["northwest"],
    "Avoid Suez / Red Sea": ["northwest", "suez", "babalmandab"],
    "Avoid Panama": ["northwest", "panama"],
    "Avoid Suez and Panama": ["northwest", "suez", "babalmandab", "panama"],
}
LANES = [("Abidjan", "Amsterdam", "beans"), ("Tema", "NhavaSheva", "beans"),
         ("Guayaquil", "Amsterdam", "beans"), ("Guayaquil", "NhavaSheva", "beans"),
         ("Amsterdam", "JebelAli", "chocolate"), ("Amsterdam", "NhavaSheva", "chocolate")]


def ocean_routes():
    rows = []
    for a, b, cargo in LANES:
        seen = set()
        for label, restr in ROUTE_OPTIONS.items():
            r = sr.searoute(list(M.PORTS[a]), list(M.PORTS[b]), units="naut", restrictions=restr, return_passages=True)
            d = r["properties"]["length"]
            passes = ", ".join(r["properties"].get("traversed_passages") or []) or "none"
            key = round(d)
            if key in seen:
                continue
            seen.add(key)
            mass = 1.0 if cargo == "beans" else M.FG_MASS
            mult = 1.0 if cargo == "beans" else M.REEFER_MULT
            rows.append(dict(lane=f"{a} -> {b}", cargo=cargo, route=label, passes_through=passes, nm=round(d),
                             days=round(M.days(d), 1), freight_usd_per_tBE=round(M.FREIGHT_T_NM * mult * d * mass, 1),
                             co2_kg_per_tBE=round(M.EF_T_NM * d * mass * (1 if cargo == "beans" else M.REEFER_EF_MULT) * 1000, 1)))
    df = pd.DataFrame(rows)
    df["extra_days_vs_shortest"] = df.groupby("lane").days.transform(lambda s: (s - s.min()).round(1))
    df.to_csv(os.path.join(OUT, "route_options.csv"), index=False)
    return df


# ==========================================================================
# 2b. SAILING-SPEED OPTIMISATION (slow steaming)
# ==========================================================================
FUEL_SHARE = 0.45     # [A] share of freight cost that is bunker fuel at 14 knots
BASE_KN = 14


def speed_cost(dist_nm, value_per_t, mass, mult, carbon, v):
    """US$ per t-BE at speed v: non-fuel freight + fuel (∝ v²/distance) + carbon + in-transit inventory."""
    f14 = M.FREIGHT_T_NM * mult * dist_nm * mass
    k = (v / BASE_KN) ** 2
    fuel = f14 * FUEL_SHARE * k
    co2 = M.EF_T_NM * dist_nm * mass * k
    days = dist_nm / (24 * v)
    hold = M.HOLD_RATE * value_per_t * days / 365
    return f14 * (1 - FUEL_SHARE) + fuel + carbon * co2 + hold, co2, days


def speed_opt():
    cases = [("Beans: Abidjan -> Amsterdam", M.nm("Abidjan", "Amsterdam"), M.BEAN_PRICE, 1.0, 1.0),
             ("Chocolate: Amsterdam -> Jebel Ali", M.nm("Amsterdam", "JebelAli"), M.FG_VALUE, M.FG_MASS, M.REEFER_MULT)]
    speeds = [v / 10 for v in range(80, 241)]
    rows, curves = [], {}
    for name, d, val, mass, mult in cases:
        for carbon in (0, 80, 200):
            costs = [speed_cost(d, val, mass, mult, carbon, v) for v in speeds]
            i = min(range(len(speeds)), key=lambda j: costs[j][0])
            base = speed_cost(d, val, mass, mult, carbon, BASE_KN)
            rows.append(dict(case=name, carbon_usd_t=carbon, optimal_knots=speeds[i],
                             cost_at_opt=round(costs[i][0], 1), cost_at_14kn=round(base[0], 1),
                             days_at_opt=round(costs[i][2], 1), co2_change_vs_14kn=f"{costs[i][1] / base[1] - 1:+.0%}"))
            if carbon == 80:
                curves[name] = [c[0] for c in costs]
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "speed_optimisation.csv"), index=False)

    fig, axes = plt.subplots(1, 2, figsize=(9.5, 3.6))
    for ax, (name, ys), col in zip(axes, curves.items(), (C[0], C[1])):
        ax.plot(speeds, ys, color=col)
        opt = df[(df.case == name) & (df.carbon_usd_t == 80)].iloc[0]
        ax.axvline(opt.optimal_knots, ls="--", color="grey", lw=0.8)
        ax.annotate(f"optimum {opt.optimal_knots:.1f} kn", (opt.optimal_knots, opt.cost_at_opt), xytext=(8, 18),
                    textcoords="offset points", fontsize=8)
        ax.set_xlabel("Sailing speed (knots)"); ax.set_ylabel("US$ per t-BE"); ax.grid(alpha=0.3)
        M._style(ax, name)
    fig.suptitle("Cost-optimal sailing speed (carbon US$80/t)", fontsize=11, fontweight="bold", x=0.02, ha="left")
    M._save(fig, "fig12_speed_optimisation.png")
    return df


# ==========================================================================
# 2c. INDIA DISTRIBUTION: capacitated vehicle-routing problem (exact MILP)
# ==========================================================================
# India plant (Panvel, near Nhava Sheva) -> regional DCs. Weekly replenishment of the premium/gifting range.
NODES = {  # lon, lat ; urban-agglomeration population 2011 (millions) [S: Census of India 2011]
    "Plant (Panvel)": (73.11, 18.99, 0),
    "Delhi": (77.21, 28.61, 16.3), "Kolkata": (88.36, 22.57, 14.1), "Chennai": (80.27, 13.08, 8.7),
    "Bengaluru": (77.59, 12.97, 8.5), "Hyderabad": (78.49, 17.39, 7.7), "Ahmedabad": (72.57, 23.02, 6.4),
    "Pune": (73.86, 18.52, 5.0), "Jaipur": (75.79, 26.91, 3.0), "Lucknow": (80.95, 26.85, 2.9),
    "Nagpur": (79.09, 21.15, 2.5),
}
WEEKLY_T = 60          # [A] tonnes/week of the range, split by population
TRUCK_T = 16           # [A] 32-ft multi-axle truck payload
COST_KM = 1.1          # [A] US$ per truck-km (~INR 90)
TRUCK_FIXED = 150      # [A] US$ per truck dispatched


def road_distances():
    f = os.path.join(DATA, "osrm_india_distances.json")
    if not os.path.exists(f):
        coords = ";".join(f"{lon},{lat}" for lon, lat, _ in NODES.values())
        url = f"https://router.project-osrm.org/table/v1/driving/{coords}?annotations=distance"
        req = urllib.request.Request(url, headers={"User-Agent": "student-supply-chain-model"})
        with urllib.request.urlopen(req, timeout=60) as r:
            json.dump(json.load(r), open(f, "w"))
    D = json.load(open(f))["distances"]
    names = list(NODES)
    return {(names[i], names[j]): D[i][j] / 1000 for i in range(len(names)) for j in range(len(names))}


def vrp():
    dist = road_distances()
    names = list(NODES)
    depot, cust = names[0], names[1:]
    pop = sum(NODES[c][2] for c in cust)
    q = {c: round(WEEKLY_T * NODES[c][2] / pop, 2) for c in cust}
    m = pulp.LpProblem("cvrp", pulp.LpMinimize)
    x = {(i, j): pulp.LpVariable(f"x_{a}_{b}", cat="Binary") for a, i in enumerate(names)
         for b, j in enumerate(names) if i != j}
    load = {c: pulp.LpVariable(f"u_{k}", lowBound=q[c], upBound=TRUCK_T) for k, c in enumerate(cust)}
    trucks = pulp.lpSum(x[depot, j] for j in cust)
    m += pulp.lpSum(COST_KM * dist[i, j] * v for (i, j), v in x.items()) + TRUCK_FIXED * trucks
    for c in cust:
        m += pulp.lpSum(x[i, c] for i in names if i != c) == 1
        m += pulp.lpSum(x[c, j] for j in names if j != c) == 1
    m += trucks == pulp.lpSum(x[i, depot] for i in cust)
    for i in cust:   # MTZ load constraints: eliminate subtours and respect capacity
        for j in cust:
            if i != j:
                m += load[j] >= load[i] + q[j] - TRUCK_T * (1 - x[i, j])
    t0 = time.time()
    status = m.solve(pulp.PULP_CBC_CMD(msg=0, timeLimit=300))
    secs = time.time() - t0
    arcs = [(i, j) for (i, j), v in x.items() if v.value() > 0.5]
    routes = []
    for start in [j for (i, j) in arcs if i == depot]:
        r, cur = [depot, start], start
        while cur != depot:
            cur = next(j for (i, j) in arcs if i == cur)
            r.append(cur)
        routes.append(r)
    rows = []
    for k, r in enumerate(routes, 1):
        km = sum(dist[r[i], r[i + 1]] for i in range(len(r) - 1))
        rows.append(dict(truck=k, route=" -> ".join(s.replace("Plant (Panvel)", "Plant") for s in r),
                         stops=len(r) - 2, load_t=round(sum(q[s] for s in r[1:-1]), 1), km=round(km),
                         cost_usd=round(km * COST_KM + TRUCK_FIXED)))
    rdf = pd.DataFrame(rows)
    direct_km = sum(2 * dist[depot, c] for c in cust)   # benchmark: one dedicated truck per city
    direct_cost = sum(math.ceil(q[c] / TRUCK_T) * (2 * dist[depot, c] * COST_KM + TRUCK_FIXED) for c in cust)
    summary = dict(status=pulp.LpStatus[status], solve_seconds=round(secs, 1), trucks=len(routes),
                   km=round(rdf.km.sum()), cost_usd=round(pulp.value(m.objective)),
                   direct_km=round(direct_km), direct_cost_usd=round(direct_cost))
    rdf.to_csv(os.path.join(OUT, "vrp_routes.csv"), index=False)
    pd.DataFrame([summary]).to_csv(os.path.join(OUT, "vrp_summary.csv"), index=False)
    pd.DataFrame([dict(city=c, weekly_t=q[c], road_km_from_plant=round(dist[depot, c])) for c in cust]) \
        .to_csv(os.path.join(OUT, "vrp_demand.csv"), index=False)

    fig, ax = plt.subplots(figsize=(6.2, 6.4))
    for k, r in enumerate(routes):
        xs = [NODES[s][0] for s in r]; ys = [NODES[s][1] for s in r]
        ax.plot(xs, ys, "-", color=C[k % len(C)], lw=1.8, label=f"Truck {k + 1}")
    for n, (lon, lat, p) in NODES.items():
        ax.scatter(lon, lat, s=120 if p == 0 else 20 + 8 * p, color="black" if p == 0 else "white",
                   edgecolor="black", zorder=3, marker="s" if p == 0 else "o")
        ax.annotate(n if p == 0 else f"{n} ({q[n]:.1f} t)", (lon, lat), xytext=(5, -12) if n == "Chennai" else (-60, -14) if n == "Bengaluru" else (5, 4),
                    textcoords="offset points", fontsize=7.5)
    ax.set_xlabel("Longitude"); ax.set_ylabel("Latitude"); ax.set_aspect("equal"); ax.legend(frameon=False, fontsize=7.5)
    ax.grid(alpha=0.2)
    M._style(ax, "Optimal weekly truck routes from the India plant")
    M._save(fig, "fig13_vrp_routes.png")
    return rdf, summary


if __name__ == "__main__":
    print(kraljic()[["category", "profit_impact", "supply_risk", "quadrant"]].to_string(index=False))
    print(ocean_routes().to_string(index=False))
    print(speed_opt().to_string(index=False))
    r, s = vrp()
    print(r.to_string(index=False)); print(s)
