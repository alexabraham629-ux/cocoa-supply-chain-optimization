"""
Designing a Resilient and Sustainable Global Supply Chain: Chocolate (cocoa)
Two-stage stochastic network model (mixed-integer linear programme, PuLP 2.9 + CBC).

Run (from this folder):  python cocoa_network_model.py
Inputs : ./data   (public data: ICCO, UN Comtrade, FRED/IMF price)
Outputs: ./outputs (CSV tables + PNG charts)

Units: flows in tonnes of cocoa-bean equivalent (t-BE) per year, so beans,
semi-finished cocoa mass and finished chocolate share one mass balance.
Every parameter is tagged in PARAMS: S = public source, D = derived from a
public source, A = assumption (tested in the sensitivity runs).
"""
from __future__ import annotations

import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
import pulp
import searoute as sr

HERE = os.path.dirname(os.path.abspath(__file__))
DATA, OUT = os.path.join(HERE, "data"), os.path.join(HERE, "outputs")
os.makedirs(OUT, exist_ok=True)

# ==========================================================================
# 1. PUBLIC DATA
# ==========================================================================
price_hist = pd.read_csv(os.path.join(DATA, "fred_PCOCOUSDM.csv"), parse_dates=["observation_date"])
price_hist.columns = ["date", "usd_t"]
BEAN_PRICE = float(price_hist.usd_t.iloc[-1])           # [S] IMF cocoa price, latest month (FRED PCOCOUSDM)
PRICE_MONTH = price_hist.date.iloc[-1].strftime("%b %Y")
avg = price_hist.set_index("date").usd_t.resample("YE").mean()
SHOCK_PRICE_MULT = float(avg.loc["2024"].iloc[0] / avg.loc["2023"].iloc[0])   # [D] 2024 vs 2023 average


def comtrade(reporter_file: str) -> pd.DataFrame:
    names = {p["id"]: p["text"] for p in
             json.load(open(os.path.join(DATA, "comtrade_partners.json"), encoding="utf-8"))["results"]}
    d = pd.DataFrame(json.load(open(os.path.join(DATA, reporter_file)))["data"])
    d = d[d.partnerCode != 0].assign(partner=lambda x: x.partnerCode.map(names).str.replace("Côte", "Cote"))
    d = d.groupby("partner")[["netWgt", "primaryValue"]].sum()
    d["tonnes"] = d.netWgt / 1000
    d["usd_per_t"] = d.primaryValue / d.tonnes
    d["share"] = d.tonnes / d.tonnes.sum()
    return d.sort_values("tonnes", ascending=False)


NL_IMP = comtrade("comtrade_528_1801_M_2024.json")      # [S] Netherlands imports HS1801, 2024
IN_IMP = comtrade("comtrade_699_1801_M_2024.json")      # [S] India imports HS1801, 2024

PORTS = {  # lon, lat
    "Abidjan": (-4.02, 5.30), "Tema": (0.02, 5.63), "Lagos": (3.39, 6.44),
    "Douala": (9.70, 4.05), "Guayaquil": (-79.90, -2.20),
    "Amsterdam": (4.80, 52.40), "NhavaSheva": (72.95, 18.95), "JebelAli": (55.03, 25.01),
}
# ICCO 2023/24 production (kt) and the 2022/23 -> 2023/24 change [S]
ORIGINS = {
    "Cote d'Ivoire": dict(port="Abidjan", prod_kt=1674, prev_kt=2241),
    "Ghana":         dict(port="Tema", prod_kt=449, prev_kt=654),
    "Nigeria":       dict(port="Lagos", prod_kt=350, prev_kt=315),
    "Cameroon":      dict(port="Douala", prod_kt=320, prev_kt=270),
    "Ecuador":       dict(port="Guayaquil", prod_kt=419, prev_kt=454),
}
# Origin price index = Netherlands 2024 import unit value relative to Cote d'Ivoire [D]
for o in ORIGINS:
    ORIGINS[o]["price_idx"] = NL_IMP.loc[o, "usd_per_t"] / NL_IMP.loc["Cote d'Ivoire", "usd_per_t"]
BUY_SHARE = 0.05          # [A] firm can buy at most 5% of a country's crop
FORWARD_PREMIUM = 0.02    # [A] cost of locking a forward contract vs spot
RESALE_HAIRCUT = 0.10     # [A] loss when reselling surplus contracted beans

PLANTS = {  # final chocolate manufacturing; grid = tCO2/MWh [S/A]
    "Netherlands plant": dict(port="Amsterdam", cap=80_000, proc=1100, kwh=600, grid=0.27, country="EU"),
    "India plant":       dict(port="NhavaSheva", cap=15_000, proc=750, kwh=600, grid=0.71, country="India"),
}
EXPANSION = {"India plant": dict(cap=30_000, fixed=6.0e6)}            # [A]
GRINDER = dict(name="Origin grinder (Abidjan)", port="Abidjan", cap=40_000, fixed=5.0e6,
               proc=350, kwh=250, grid=0.45, mass=0.80)                # [A]
GRIND_SAVING, GRIND_KWH = 350, 250                                     # [A]

MARKETS = {"EU": dict(port="Amsterdam", demand=60_000, country="EU"),
           "India": dict(port="NhavaSheva", demand=25_000, country="India"),
           "GCC": dict(port="JebelAli", demand=10_000, country="GCC")}   # [A] t-BE / yr
NO_LANE = {("India plant", "EU")}   # Indian chocolate into EU faces EU agri-component duty; not modelled

# Import duties, ad valorem on CIF value [S]
DUTY = {("India", "bean"): 0.165,   # BCD 15% + SWS 10% of BCD
        ("India", "semi"): 0.33,    # cocoa paste/butter BCD 30% + SWS
        ("India", "fg"): 0.33,      # chocolate HS1806 BCD 30% + SWS
        ("EU", "bean"): 0.0,        # EU HS1801 erga omnes 0%
        ("EU", "semi"): 0.0,        # Cote d'Ivoire-EU EPA: duty-free access
        ("GCC", "fg"): 0.05}        # GCC common external tariff

WCI_40FT, T_PER_40FT, WCI_AVG_NM = 4032, 25, 10_000
FREIGHT_T_NM = WCI_40FT / T_PER_40FT / WCI_AVG_NM    # [D] Drewry WCI composite 26 Nov 2026 -> US$/t-nm
SEMI_VALUE_MULT = 1.10                                # [A] value of semi-finished vs beans
FG_MASS, REEFER_MULT = 2.5, 1.5                       # [A]
LOCAL_DELIVERY, LOCAL_DAYS = 60, 3                    # [A]
SPEED_KN, DWELL_DAYS = 14, 8                          # [A]
EF_T_NM = 0.0091 * 1.852 / 1000                       # [S] GLEC ~9.1 gCO2e/t-km (WTW, 10 t/TEU)
REEFER_EF_MULT = 1.3                                  # [A]
CARBON_PRICE = 80                                     # [S] EU ETS order of magnitude
HOLD_RATE, FG_VALUE, LOST_SALES = 0.15, 20_000, 25_000   # [A]
LT_TARGET = {"India": 15, "GCC": 20}                  # [A] service policy (days, plant to shelf)
GREEN_PREMIUM, GREEN_EF = 35, 0.03                    # [A] US$/MWh for renewable power (PPA/open access); tCO2/MWh residual
GCC_DC = dict(fixed=1.5e6, handling=40, stock_days=30)  # [A] forward-stocked DC at Jebel Ali

PARAMS = pd.DataFrame([
    ("Bean price", f"US${BEAN_PRICE:,.0f}/t", "S", f"IMF cocoa price via FRED PCOCOUSDM, {PRICE_MONTH}"),
    ("Origin production & 2023/24 drop", "CIV 1,674 kt (-25%), GHA 449 kt (-31%)", "S", "ICCO QBCS Vol. LI No. 2"),
    ("Origin price differentials", "NL 2024 import unit values vs CIV", "D", "UN Comtrade HS1801, reporter Netherlands"),
    ("Crop-shock price multiplier", f"x{SHOCK_PRICE_MULT:.2f}", "D", "FRED/IMF: 2024 avg / 2023 avg"),
    ("Sea distances", "with / without Suez", "S", "searoute open-source maritime network"),
    ("Freight rate", f"US${FREIGHT_T_NM:.4f}/t-nm", "D", "Drewry WCI US$4,032/40ft (26 Nov 2026), 25 t/FEU, ~10,000 nm"),
    ("Red Sea diversion", "Suez closed, freight x2", "S/A", "UNCTAD: Cape route adds ~12 days Asia-Europe"),
    ("India import duty", "beans 16.5%, paste/butter 33%, chocolate 33%", "S", "India customs tariff (BCD + SWS)"),
    ("EU import duty", "beans 0%; CIV semi-finished 0% (EPA)", "S", "EU TARIC 1801; EU-CIV stepping-stone EPA"),
    ("Ship emissions", "9.1 gCO2e/t-km", "S", "GLEC Framework container factors"),
    ("Grid factors", "NL 0.27, IN 0.71, CIV 0.45 tCO2/MWh", "S/A", "Ember / CEA indicative; CIV assumed"),
    ("Carbon price", "US$80/tCO2e", "S", "EU ETS order of magnitude (shipping in ETS since 2024)"),
    ("Demand, capacities, unit & fixed costs, holding, lost sales", "see code", "A", "Representative firm; sensitivity-tested"),
], columns=["parameter", "value", "type", "source"])

# ==========================================================================
# 2. DISTANCES, LEAD TIMES, LANES
# ==========================================================================
_cache: dict = {}


def nm(a: str, b: str, suez: bool = True) -> float:
    if a == b:
        return 0.0
    key = (a, b, suez)
    if key not in _cache:
        r = ["northwest"] + ([] if suez else ["suez", "babalmandab"])
        _cache[key] = sr.searoute(list(PORTS[a]), list(PORTS[b]), units="naut", restrictions=r)["properties"]["length"]
    return _cache[key]


def days(dist: float) -> float:
    return LOCAL_DAYS if dist == 0 else dist / (SPEED_KN * 24) + DWELL_DAYS


SCENARIOS = {  # probabilities are assumptions [A]; shock sizes from public data
    "Base": dict(p=0.55, avail={}, price=1.0, suez=True, freight=1.0, carbon=CARBON_PRICE),
    "West Africa crop shock": dict(p=0.15, avail={o: ORIGINS[o]["prod_kt"] / ORIGINS[o]["prev_kt"]
                                                  for o in ("Cote d'Ivoire", "Ghana")},
                                   price=SHOCK_PRICE_MULT, suez=True, freight=1.0, carbon=CARBON_PRICE),
    "Red Sea closure": dict(p=0.15, avail={}, price=1.0, suez=False, freight=2.0, carbon=CARBON_PRICE),
    "Crop shock + Red Sea": dict(p=0.05, avail={o: ORIGINS[o]["prod_kt"] / ORIGINS[o]["prev_kt"]
                                                for o in ("Cote d'Ivoire", "Ghana")},
                                 price=SHOCK_PRICE_MULT, suez=False, freight=2.0, carbon=CARBON_PRICE),
    "Carbon price spike": dict(p=0.10, avail={}, price=1.0, suez=True, freight=1.0, carbon=200),
}


def lanes(sc: dict) -> dict:
    """Per-lane unit freight (US$/t-BE), CO2 (t/t-BE), days, duty rate and destination country."""
    fr, suez = FREIGHT_T_NM * sc["freight"], sc["suez"]
    L = {}
    sites = {**{p: PLANTS[p] for p in PLANTS}, GRINDER["name"]: dict(port=GRINDER["port"], country="CIV")}
    for o, od in ORIGINS.items():
        for s, sp in sites.items():
            if s == GRINDER["name"] and o != "Cote d'Ivoire":
                continue
            d = nm(od["port"], sp["port"], suez)
            L[("bean", o, s)] = dict(cost=fr * d, co2=EF_T_NM * d, days=days(d),
                                     duty=DUTY.get((sp["country"], "bean"), 0.0))
    for p, pd_ in PLANTS.items():
        d = nm(GRINDER["port"], pd_["port"], suez)
        L[("semi", GRINDER["name"], p)] = dict(cost=fr * d * GRINDER["mass"], co2=EF_T_NM * d * GRINDER["mass"],
                                              days=days(d), duty=DUTY.get((pd_["country"], "semi"), 0.0))
        for k, kd in MARKETS.items():
            if (p, k) in NO_LANE:
                continue
            d = nm(pd_["port"], kd["port"], suez)
            same = pd_["country"] == kd["country"]
            L[("fg", p, k)] = dict(cost=(LOCAL_DELIVERY if d == 0 else fr * REEFER_MULT * d) * FG_MASS,
                                   co2=EF_T_NM * REEFER_EF_MULT * d * FG_MASS, days=days(d),
                                   duty=0.0 if same else DUTY.get((kd["country"], "fg"), 0.0))
            if k == "GCC":   # same voyage, but customers are served from DC stock in LOCAL_DAYS
                L[("fgdc", p, k)] = dict(L[("fg", p, k)], cost=L[("fg", p, k)]["cost"] + GCC_DC["handling"] * FG_MASS,
                                         days=LOCAL_DAYS, stock_days=GCC_DC["stock_days"])
    return L


# ==========================================================================
# 3. MODEL
# ==========================================================================
FAC = ["India expansion", "Origin grinder", "GCC DC"]
FGS = ("fg", "fgdc")


def _n(s: str) -> str:
    return "".join(ch for ch in s if ch.isalnum())


def build(scen: dict, design: dict | None = None, contracts: dict | None = None,
          max_origin_share: float | None = None, lt_cap: dict | None = LT_TARGET,
          co2_cap: float | None = None, no_contracts: bool = False, no_unmet: bool = False):
    """First stage (shared by all scenarios): facility opening + forward contract volumes.
    Second stage (per scenario): spot buying, resale, flows, unmet demand."""
    m = pulp.LpProblem("cocoa_network", pulp.LpMinimize)
    y = {f: pulp.LpVariable(f"open_{i}", cat="Binary") for i, f in enumerate(FAC)}
    for f, v in (design or {}).items():
        y[f].lowBound = y[f].upBound = v
    c = {o: pulp.LpVariable(f"contract_{i}", lowBound=0) for i, o in enumerate(ORIGINS)}
    for o in ORIGINS:
        cap = ORIGINS[o]["prod_kt"] * 1000 * BUY_SHARE
        c[o].upBound = 0 if no_contracts else cap
        if contracts is not None:
            c[o].lowBound = c[o].upBound = contracts.get(o, 0.0)
    if contracts is None:   # no over-contracting: a hedge, not a bet on reselling
        m += pulp.lpSum(c.values()) <= sum(k["demand"] for k in MARKETS.values())
    fixed = (y["India expansion"] * EXPANSION["India plant"]["fixed"] + y["Origin grinder"] * GRINDER["fixed"]
             + y["GCC DC"] * GCC_DC["fixed"])
    obj, parts = [fixed], {}
    for sn, sc in scen.items():
        L, tag = lanes(sc), "".join(ch for ch in sn if ch.isalnum())
        x = {l: pulp.LpVariable(f"x_{tag}_{i}", lowBound=0) for i, l in enumerate(L)}
        spot = {o: pulp.LpVariable(f"spot_{tag}_{i}", lowBound=0) for i, o in enumerate(ORIGINS)}
        resale = {o: pulp.LpVariable(f"resale_{tag}_{i}", lowBound=0) for i, o in enumerate(ORIGINS)}
        u = {k: pulp.LpVariable(f"u_{tag}_{k}", lowBound=0, upBound=0 if no_unmet else None) for k in MARKETS}
        green = {p: pulp.LpVariable(f"green_{tag}_{i}", lowBound=0) for i, p in enumerate(PLANTS)}
        bean_cost, spot_px = [], {}
        for o, od in ORIGINS.items():
            a = sc["avail"].get(o, 1.0)
            cap = od["prod_kt"] * 1000 * BUY_SHARE * a
            delivered = c[o] * a                        # force majeure cuts contracts pro rata
            spot_px[o] = BEAN_PRICE * od["price_idx"] * sc["price"]
            c_px = BEAN_PRICE * od["price_idx"] * (1 + FORWARD_PREMIUM)
            m += (spot[o] <= cap - delivered, f"spotcap_{tag}_{_n(o)}")
            m += resale[o] <= delivered
            m += pulp.lpSum(v for l, v in x.items() if l[0] == "bean" and l[1] == o) == delivered + spot[o] - resale[o]
            # surplus contracted beans are sold back at contract price less a haircut (no windfall)
            bean_cost += [c_px * delivered, spot_px[o] * spot[o], -(1 - RESALE_HAIRCUT) * c_px * resale[o]]
        g_in = pulp.lpSum(v for l, v in x.items() if l[0] == "bean" and l[2] == GRINDER["name"])
        m += g_in == pulp.lpSum(v for l, v in x.items() if l[0] == "semi")
        m += g_in <= GRINDER["cap"] * y["Origin grinder"]
        for p in PLANTS:
            inflow = pulp.lpSum(v for l, v in x.items() if l[0] in ("bean", "semi") and l[2] == p)
            out = pulp.lpSum(v for l, v in x.items() if l[0] in FGS and l[1] == p)
            m += inflow == out
            m += green[p] <= out
            m += (out <= PLANTS[p]["cap"] + (EXPANSION[p]["cap"] * y["India expansion"] if p in EXPANSION else 0),
                  f"plantcap_{tag}_{_n(p)}")
        for k, kd in MARKETS.items():
            fg = [(l, v) for l, v in x.items() if l[0] in FGS and l[2] == k]
            m += pulp.lpSum(v for _, v in fg) + u[k] == kd["demand"]
            if lt_cap and k in lt_cap:
                m += pulp.lpSum(L[l]["days"] * v for l, v in fg) <= lt_cap[k] * kd["demand"]
        m += pulp.lpSum(v for l, v in x.items() if l[0] == "fgdc") <= MARKETS["GCC"]["demand"] * y["GCC DC"]
        beans_total = pulp.lpSum(v for l, v in x.items() if l[0] == "bean")
        if max_origin_share:
            for o in ORIGINS:
                m += pulp.lpSum(v for l, v in x.items() if l[0] == "bean" and l[1] == o) <= max_origin_share * beans_total

        avg_px = BEAN_PRICE * sc["price"]
        def value(l):
            return FG_VALUE if l[0] in FGS else avg_px * (SEMI_VALUE_MULT if l[0] == "semi" else 1.0)
        freight = pulp.lpSum(L[l]["cost"] * v for l, v in x.items())
        duty = pulp.lpSum(L[l]["duty"] * (value(l) + L[l]["cost"]) * v for l, v in x.items())
        proc = (pulp.lpSum(PLANTS[l[1]]["proc"] * v for l, v in x.items() if l[0] in FGS)
                + pulp.lpSum(GREEN_PREMIUM * PLANTS[p]["kwh"] / 1000 * green[p] for p in PLANTS)
                - pulp.lpSum(GRIND_SAVING * v for l, v in x.items() if l[0] == "semi") + GRINDER["proc"] * g_in)
        co2 = (pulp.lpSum(L[l]["co2"] * v for l, v in x.items())
               + pulp.lpSum(PLANTS[l[1]]["kwh"] * PLANTS[l[1]]["grid"] / 1000 * v for l, v in x.items() if l[0] in FGS)
               - pulp.lpSum(PLANTS[p]["kwh"] * (PLANTS[p]["grid"] - GREEN_EF) / 1000 * green[p] for p in PLANTS)
               - pulp.lpSum(GRIND_KWH * PLANTS[l[2]]["grid"] / 1000 * v for l, v in x.items() if l[0] == "semi")
               + GRINDER["kwh"] * GRINDER["grid"] / 1000 * g_in)
        if co2_cap is not None:
            m += co2 <= co2_cap
        hold = pulp.lpSum(HOLD_RATE * (L[l]["days"] + L[l].get("stock_days", 0)) / 365 * value(l) * v for l, v in x.items())
        lost = LOST_SALES * pulp.lpSum(u.values())
        beans = pulp.lpSum(bean_cost)
        total = beans + freight + duty + proc + sc["carbon"] * co2 + hold + lost
        obj.append(sc.get("p", 1.0) * total if len(scen) > 1 else total)
        parts[sn] = dict(x=x, u=u, L=L, spot=spot, green=green, resale=resale, beans=beans, freight=freight, duty=duty,
                         proc=proc, co2=co2, carbon=sc["carbon"] * co2, hold=hold, lost=lost, total=total)
    m += pulp.lpSum(obj)
    return m, y, c, parts


def solve(m):
    status = m.solve(pulp.PULP_CBC_CMD(msg=0))
    assert pulp.LpStatus[status] == "Optimal", pulp.LpStatus[status]
    return m


def summarise(y, c, parts, scen) -> list[dict]:
    rows = []
    fixed = (y["India expansion"].value() * EXPANSION["India plant"]["fixed"]
             + y["Origin grinder"].value() * GRINDER["fixed"] + y["GCC DC"].value() * GCC_DC["fixed"])
    for sn, P in parts.items():
        x, L = P["x"], P["L"]
        beans = {o: sum(v.value() for l, v in x.items() if l[0] == "bean" and l[1] == o) for o in ORIGINS}
        tot_b = sum(beans.values()) or 1
        fg = {l: v.value() for l, v in x.items() if l[0] in FGS and v.value() > 1e-6}
        lt = {k: sum(L[l]["days"] * q for l, q in fg.items() if l[2] == k) /
              max(1e-9, sum(q for l, q in fg.items() if l[2] == k)) for k in MARKETS}
        v = lambda e: pulp.value(e) / 1e6
        rows.append(dict(
            scenario=sn, probability=scen[sn].get("p", 1.0),
            india_expansion=int(round(y["India expansion"].value())),
            origin_grinder=int(round(y["Origin grinder"].value())),
            gcc_dc=int(round(y["GCC DC"].value())),
            green_share={p: round(P["green"][p].value() / max(1e-9, sum(q for l, q in fg.items() if l[1] == p)), 2) for p in PLANTS},
            contracted_t=sum(cv.value() for cv in c.values()),
            total_cost_musd=v(P["total"]) + fixed / 1e6, fixed_musd=fixed / 1e6,
            beans_musd=v(P["beans"]), freight_musd=v(P["freight"]), duty_musd=v(P["duty"]),
            processing_musd=v(P["proc"]), carbon_musd=v(P["carbon"]), holding_musd=v(P["hold"]),
            lost_sales_musd=v(P["lost"]), co2_t=pulp.value(P["co2"]),
            unmet_t=sum(uv.value() for uv in P["u"].values()),
            fill_rate=sum(fg.values()) / sum(k["demand"] for k in MARKETS.values()),
            lt_EU=lt["EU"], lt_India=lt["India"], lt_GCC=lt["GCC"],
            spot_t=sum(s.value() for s in P["spot"].values()),
            max_origin_share=max(beans.values()) / tot_b, top_origin=max(beans, key=beans.get),
            **{f"beans_{o}": q for o, q in beans.items()},
        ))
    return rows


def run(scen_names, **kw):
    scen = {s: SCENARIOS[s] for s in scen_names}
    m, y, c, parts = build(scen, **kw)
    solve(m)
    return summarise(y, c, parts, scen), y, c, parts


def flows_table(parts) -> pd.DataFrame:
    rows = []
    for sn, P in parts.items():
        for l, v in P["x"].items():
            if v.value() and v.value() > 1e-6:
                rows.append(dict(scenario=sn, stage=l[0], origin_or_site=l[1], destination=l[2],
                                 tonnes_BE=round(v.value()), freight_usd_per_t=round(P["L"][l]["cost"], 1),
                                 days=round(P["L"][l]["days"], 1), duty_rate=P["L"][l]["duty"]))
    return pd.DataFrame(rows)


# ==========================================================================
# 4. VALIDATION (model testing)
# ==========================================================================
def validate(parts, scen, tol=1e-3) -> pd.DataFrame:
    checks = []
    for sn, P in parts.items():
        x = P["x"]
        for k, kd in MARKETS.items():
            served = sum(v.value() for l, v in x.items() if l[0] in FGS and l[2] == k)
            checks.append((sn, f"demand balance: {k}", abs(served + P["u"][k].value() - kd["demand"]) < tol))
        for p in PLANTS:
            i = sum(v.value() for l, v in x.items() if l[0] in ("bean", "semi") and l[2] == p)
            o = sum(v.value() for l, v in x.items() if l[0] in FGS and l[1] == p)
            checks.append((sn, f"mass balance: {p}", abs(i - o) < tol))
        for o, od in ORIGINS.items():
            q = sum(v.value() for l, v in x.items() if l[0] == "bean" and l[1] == o)
            cap = od["prod_kt"] * 1000 * BUY_SHARE * scen[sn]["avail"].get(o, 1.0)
            checks.append((sn, f"supply cap: {o}", q <= cap + tol))
        checks.append((sn, "non-negative flows", all((v.value() or 0) >= -tol for v in x.values())))
    return pd.DataFrame(checks, columns=["scenario", "check", "passed"])


# ==========================================================================
# 5. EXPERIMENTS
# ==========================================================================
def evaluate(design, contracts, max_share) -> pd.DataFrame:
    rows = []
    for sn in SCENARIOS:
        r, *_ = run([sn], design=design, contracts=contracts, max_origin_share=max_share)
        rows.append(r[0])
    return pd.DataFrame(rows)


def main():
    pd.set_option("display.width", 220)
    PARAMS.to_csv(os.path.join(OUT, "parameters_and_sources.csv"), index=False)
    NL_IMP.head(10).to_csv(os.path.join(OUT, "comtrade_netherlands_1801_2024.csv"))
    IN_IMP.head(10).to_csv(os.path.join(OUT, "comtrade_india_1801_2024.csv"))
    print(f"Bean price {BEAN_PRICE:,.0f} ({PRICE_MONTH}); shock multiplier {SHOCK_PRICE_MULT:.2f}; "
          f"freight {FREIGHT_T_NM:.4f} $/t-nm")
    print("Origin price index:", {o: round(d["price_idx"], 3) for o, d in ORIGINS.items()})

    # 5.1 Base-case optimum (spot only, deterministic) + validation
    base, y, c, parts = run(["Base"], no_contracts=True)
    flows_table(parts).to_csv(os.path.join(OUT, "base_flows.csv"), index=False)
    val = validate(parts, SCENARIOS)
    print("Base:", {k: round(v, 2) if isinstance(v, float) else v for k, v in base[0].items()})

    # 5.2 Unit 4 strategies
    #  Speculative: bet on the base case - cheapest design, buy everything spot
    spec, sy, sc_, _ = run(["Base"], no_contracts=True)
    spec_design = {f: round(sy[f].value()) for f in FAC}
    #  Hedge: lock 100% of needs in forward contracts, diversified (<=50%/origin), all facilities
    hedge_design = {f: 1 for f in FAC}
    h, hy, hc, _ = run(["Base"], design=hedge_design, max_origin_share=0.5)
    need = {o: h[0][f"beans_{o}"] for o in ORIGINS}
    #  Flexible: stochastic optimum - choose facilities AND contract level across all scenarios
    flex, fy, fc, fparts = run(list(SCENARIOS), max_origin_share=0.5)
    flex_design = {f: round(fy[f].value()) for f in FAC}
    flex_contracts = {o: fc[o].value() for o in ORIGINS}
    val = pd.concat([val, validate(fparts, SCENARIOS)])
    val.to_csv(os.path.join(OUT, "validation_checks.csv"), index=False)
    print(f"Validation: {val.passed.sum()}/{len(val)} checks passed")

    strategies = {
        "Speculative": (spec_design, {o: 0.0 for o in ORIGINS}, None),
        "Hedge": (hedge_design, need, 0.5),
        "Flexible": (flex_design, flex_contracts, 0.5),
    }
    ev = []
    for name, (d, cn, share) in strategies.items():
        df = evaluate(d, cn, share)
        df.insert(0, "strategy", name)
        ev.append(df)
    ev = pd.concat(ev, ignore_index=True)
    ev.to_csv(os.path.join(OUT, "strategy_by_scenario.csv"), index=False)
    summ = []
    for sname, g in ev.groupby("strategy", sort=False):
        b = g[g.scenario == "Base"].iloc[0]
        summ.append({"Strategy": sname, "India expansion": b.india_expansion, "Origin grinder": b.origin_grinder,
                     "GCC DC": b.gcc_dc,
                     "Forward-contracted (kt)": b.contracted_t / 1000,
                     "Base cost (US$m)": b.total_cost_musd,
                     "Expected cost (US$m)": (g.total_cost_musd * g.probability).sum(),
                     "Worst-case cost (US$m)": g.total_cost_musd.max(),
                     "Cost std-dev (US$m)": ((g.probability * (g.total_cost_musd - (g.total_cost_musd * g.probability).sum()) ** 2).sum()) ** 0.5,
                     "Worst fill rate": g.fill_rate.min(),
                     "Expected CO2 (kt)": (g.co2_t * g.probability).sum() / 1000,
                     "Max origin share (base)": b.max_origin_share})
    summ = pd.DataFrame(summ)
    summ.to_csv(os.path.join(OUT, "strategy_summary.csv"), index=False)
    print(summ.round(3).to_string(index=False))

    # 5.3 Parameter tuning: contract-cover sweep (0-100% of flexible need)
    cover = []
    for f in [0, 0.25, 0.5, 0.75, 1.0]:
        df = evaluate(flex_design, {o: need[o] * f for o in ORIGINS}, 0.5)
        cover.append(dict(cover=f, expected=(df.total_cost_musd * df.probability).sum(),
                          worst=df.total_cost_musd.max(), base=df.loc[df.scenario == "Base", "total_cost_musd"].iloc[0]))
    cover = pd.DataFrame(cover)
    cover.to_csv(os.path.join(OUT, "sens_contract_cover.csv"), index=False)

    # 5.4 Cost vs sustainability: epsilon-constraint on CO2
    kw = dict(design=flex_design, contracts=flex_contracts, max_origin_share=0.5, no_unmet=True)
    free = run(["Base"], **kw)[0][0]
    par = []
    for f in [1.0, 0.9, 0.8, 0.7, 0.6, 0.5, 0.4, 0.3]:
        try:
            r = run(["Base"], co2_cap=free["co2_t"] * f, **kw)[0][0]
            r["co2_cap_pct"] = f
            par.append(r)
        except AssertionError:
            break
    par = pd.DataFrame(par)
    par.to_csv(os.path.join(OUT, "pareto_cost_co2.csv"), index=False)

    # 5.5 Cost vs responsiveness: GCC lead-time target sweep (design re-optimised).
    #     India is always served from the local plant (duty + lead time agree), so GCC is the test market.
    lt_rows = []
    for t in [30, 25, 20, 15, 12, 10, 6, 3]:
        r = run(["Base"], no_contracts=True, lt_cap={"India": 15, "GCC": t})[0][0]
        r["gcc_lt_target"] = t
        lt_rows.append(r)
    lt_df = pd.DataFrame(lt_rows)
    lt_df.to_csv(os.path.join(OUT, "sens_gcc_leadtime.csv"), index=False)

    # 5.6 Tornado on assumptions (flexible design, expected cost)
    ref = summ.set_index("Strategy").loc["Flexible", "Expected cost (US$m)"]
    tor = []
    for name, var, lo, hi in [("Bean price +/-30%", "BEAN_PRICE", 0.7, 1.3),
                              ("Freight rate +/-50%", "FREIGHT_T_NM", 0.5, 1.5),
                              ("Holding rate +/-50%", "HOLD_RATE", 0.5, 1.5),
                              ("Processing cost NL +/-20%", None, 0.8, 1.2),
                              ("Lost-sales penalty +/-50%", "LOST_SALES", 0.5, 1.5)]:
        res = []
        for mult in (lo, hi):
            if var:
                orig = globals()[var]; globals()[var] = orig * mult
            else:
                orig = PLANTS["Netherlands plant"]["proc"]; PLANTS["Netherlands plant"]["proc"] = orig * mult
            df = evaluate(flex_design, flex_contracts, 0.5)
            res.append((df.total_cost_musd * df.probability).sum() - ref)
            if var:
                globals()[var] = orig
            else:
                PLANTS["Netherlands plant"]["proc"] = orig
        tor.append(dict(parameter=name, low=res[0], high=res[1]))
    tor = pd.DataFrame(tor)
    tor.to_csv(os.path.join(OUT, "sens_tornado.csv"), index=False)

    charts(ev, summ, par, lt_df, tor, cover)
    risk_register().to_csv(os.path.join(OUT, "risk_register.csv"), index=False)
    return summ


# ==========================================================================
# 6. CHARTS
# ==========================================================================
C = ["#1f4e79", "#c55a11", "#548235", "#7f6000", "#7030a0", "#808080"]


def _style(ax, title):
    ax.set_title(title, loc="left", fontsize=11, fontweight="bold")
    ax.spines[["top", "right"]].set_visible(False)


def _save(fig, name):
    fig.tight_layout()
    fig.savefig(os.path.join(OUT, name), dpi=200)
    plt.close(fig)


def charts(ev, summ, par, lt_df, tor, cover):
    # F1 production concentration (ICCO)
    prod = pd.Series({"Cote d'Ivoire": 1674, "Ghana": 449, "Ecuador": 419, "Nigeria": 350, "Cameroon": 320,
                      "Brazil": 182, "Indonesia": 180, "Rest of world": 4368 - 3574}).sort_values()
    fig, ax = plt.subplots(figsize=(7, 3.6))
    ax.barh(prod.index, prod.values, color=[C[1] if i in ("Cote d'Ivoire", "Ghana") else C[0] for i in prod.index])
    for i, v in enumerate(prod.values):
        ax.text(v + 20, i, f"{v:,} kt ({v / 4368:.0%})", va="center", fontsize=8)
    ax.set_xlabel("thousand tonnes, 2023/24 (ICCO)"); ax.set_xlim(0, 2000)
    _style(ax, "Two countries grow almost half the world's cocoa")
    _save(fig, "fig1_origin_concentration.png")

    # F2 price history (FRED/IMF)
    fig, ax = plt.subplots(figsize=(7.5, 3.4))
    h = price_hist[price_hist.date >= "2015-01-01"]
    ax.plot(h.date, h.usd_t, color=C[1], lw=1.6)
    pk = h.loc[h.usd_t.idxmax()]
    ax.annotate(f"peak US${pk.usd_t:,.0f}/t ({pk.date:%b %Y})", (pk.date, pk.usd_t), xytext=(-150, -5),
                textcoords="offset points", fontsize=8, arrowprops=dict(arrowstyle="-", lw=0.6))
    ax.set_ylabel("US$ per tonne"); ax.grid(axis="y", alpha=0.3)
    _style(ax, "Cocoa price, monthly (IMF via FRED PCOCOUSDM)")
    _save(fig, "fig2_cocoa_price.png")

    # F3 import origins (Comtrade)
    fig, axes = plt.subplots(1, 2, figsize=(9, 3.4))
    for ax, d, t in [(axes[0], NL_IMP, "Netherlands (818 kt)"), (axes[1], IN_IMP, "India (29 kt)")]:
        top = d.share.head(5)
        top = pd.concat([top, pd.Series({"Others": 1 - top.sum()})]).iloc[::-1]
        ax.barh(top.index, top.values * 100, color=C[0])
        for i, v in enumerate(top.values):
            ax.text(v * 100 + 1, i, f"{v:.0%}", va="center", fontsize=8)
        ax.set_xlim(0, 50); ax.set_xlabel("% of 2024 bean imports by weight")
        _style(ax, t)
    fig.suptitle("Where cocoa beans come from (UN Comtrade, HS 1801, 2024)", fontsize=11, fontweight="bold", x=0.02, ha="left")
    _save(fig, "fig3_import_origins.png")

    # F4 strategy x scenario cost
    piv = ev.pivot_table(index="scenario", columns="strategy", values="total_cost_musd").loc[list(SCENARIOS)]
    piv = piv[["Speculative", "Hedge", "Flexible"]]
    fig, ax = plt.subplots(figsize=(8.5, 4))
    w = 0.27
    for i, col in enumerate(piv.columns):
        ax.bar([j + (i - 1) * w for j in range(len(piv))], piv[col], w, label=col, color=C[i])
    ax.set_xticks(range(len(piv))); ax.set_xticklabels(piv.index, fontsize=8)
    ax.set_ylabel("Total annual cost (US$ m)"); ax.legend(frameon=False, fontsize=8)
    ax.grid(axis="y", alpha=0.3)
    _style(ax, "Annual supply-chain cost of each strategy, by scenario")
    _save(fig, "fig4_strategy_scenarios.png")

    # F5 risk-return of strategies
    fig, ax = plt.subplots(figsize=(6.5, 4))
    for i, r in summ.iterrows():
        ax.scatter(r["Expected cost (US$m)"], r["Worst-case cost (US$m)"], s=120, color=C[i], zorder=3)
        ax.annotate(r.Strategy, (r["Expected cost (US$m)"], r["Worst-case cost (US$m)"]), xytext=(8, 4),
                    textcoords="offset points", fontsize=9)
    ax.set_xlabel("Expected annual cost (US$ m)"); ax.set_ylabel("Worst-case annual cost (US$ m)")
    ax.grid(alpha=0.3)
    _style(ax, "Expected vs worst-case cost: lower-left is better")
    _save(fig, "fig5_strategy_risk_return.png")

    # F6 Pareto cost vs CO2
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(par.co2_t / 1000, par.total_cost_musd - par.carbon_musd, "o-", color=C[2])
    for _, r in par.iterrows():
        ax.annotate(f"cap {r.co2_cap_pct:.0%}", (r.co2_t / 1000, r.total_cost_musd - r.carbon_musd), fontsize=7,
                    xytext=(4, 4), textcoords="offset points")
    ax.set_xlabel("Supply-chain CO2e (kt/yr: ocean freight + processing energy)")
    ax.set_ylabel("Cost excl. carbon charge (US$ m)"); ax.grid(alpha=0.3)
    _style(ax, "Cost vs sustainability: Pareto frontier")
    _save(fig, "fig6_pareto_cost_co2.png")

    # F7 cost vs responsiveness
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.plot(lt_df.lt_GCC, lt_df.total_cost_musd, "o-", color=C[1])
    for _, r in lt_df.iterrows():
        ax.annotate(f"{r.gcc_lt_target:.0f}d{' +DC' if r.gcc_dc else ''}", (r.lt_GCC, r.total_cost_musd), fontsize=7,
                    xytext=(4, -10), textcoords="offset points")
    ax.set_xlabel("Average order-to-shelf lead time to GCC customers (days)"); ax.set_ylabel("Total annual cost (US$ m)")
    ax.invert_xaxis(); ax.grid(alpha=0.3)
    _style(ax, "Cost vs responsiveness (GCC market)")
    _save(fig, "fig7_cost_vs_leadtime.png")

    # F8 contract cover tuning
    fig, ax = plt.subplots(figsize=(7, 3.8))
    ax.plot(cover.cover * 100, cover.expected, "o-", color=C[0], label="Expected cost")
    ax.plot(cover.cover * 100, cover.worst, "s--", color=C[1], label="Worst-case cost")
    ax.plot(cover.cover * 100, cover.base, "^:", color=C[2], label="Base-case cost")
    ax.set_xlabel("Share of bean needs bought forward (%)"); ax.set_ylabel("US$ m / yr")
    ax.legend(frameon=False, fontsize=8); ax.grid(alpha=0.3)
    _style(ax, "Tuning the hedge: how much to buy forward?")
    _save(fig, "fig8_contract_cover.png")

    # F9 tornado
    fig, ax = plt.subplots(figsize=(7, 3))
    t = tor.reindex(tor[["low", "high"]].abs().max(axis=1).sort_values().index)
    ax.barh(t.parameter, t.low, color=C[2], label="Low value")
    ax.barh(t.parameter, t.high, color=C[1], label="High value")
    ax.axvline(0, color="black", lw=0.8)
    ax.set_xlabel("Change in expected annual cost (US$ m)"); ax.legend(frameon=False, fontsize=8)
    _style(ax, "Which assumptions move the answer most?")
    _save(fig, "fig9_tornado.png")

    # F10 risk heat map
    risks = risk_register()
    fig, ax = plt.subplots(figsize=(7, 5))
    for li in range(1, 6):
        for im in range(1, 6):
            s = li * im
            ax.add_patch(plt.Rectangle((im - 0.5, li - 0.5), 1, 1, alpha=0.45,
                                       color="#c00000" if s >= 15 else "#ed7d31" if s >= 10 else "#ffd966" if s >= 5 else "#a9d18e"))
    placed = {}
    for _, r in risks.iterrows():
        key = (r.impact, r.likelihood)
        n = placed.get(key, 0); placed[key] = n + 1
        ax.text(r.impact - 0.38 + (n % 3) * 0.27, r.likelihood + 0.22 - (n // 3) * 0.3, r.id, fontsize=8, fontweight="bold")
    ax.set_xlim(0.5, 5.5); ax.set_ylim(0.5, 5.5); ax.set_xticks(range(1, 6)); ax.set_yticks(range(1, 6))
    ax.set_xlabel("Impact (1-5)"); ax.set_ylabel("Likelihood (1-5)")
    _style(ax, "Risk heat map (IDs = risk register)")
    _save(fig, "fig10_risk_heatmap.png")


def risk_register() -> pd.DataFrame:
    R = [
        ("R1", "Supply", "West African crop failure (weather, swollen-shoot virus); 2023/24 CIV -25%, GHA -31%", 4, 5),
        ("R2", "Market", "Cocoa price volatility (record US$12,931/t ICE, Dec 2024)", 5, 4),
        ("R3", "Logistics", "Red Sea / Suez closure on Europe-Asia finished-goods lanes", 3, 3),
        ("R4", "Regulatory", "EUDR non-compliance from 30 Dec 2026: beans not geolocated / deforestation-free", 4, 5),
        ("R5", "Social", "Child labour in supply base (1.56 m children, NORC 2020)", 4, 5),
        ("R6", "Security", "Cargo theft, tampering or smuggling between farm, warehouse and port", 3, 3),
        ("R7", "Quality", "Bean mould / chocolate bloom from humidity and heat in transit", 3, 3),
        ("R8", "Fraud", "False certificates or mixing of non-traceable beans into certified lots", 3, 4),
        ("R9", "Cyber", "Ransomware on ERP, port community or forwarder systems", 2, 4),
        ("R10", "Political", "Export-policy change, taxes, unrest in an origin country", 3, 4),
        ("R11", "Trade policy", "Tariff change: India duty on chocolate 30% + SWS", 2, 3),
        ("R12", "Climate transition", "Rising carbon price on shipping (EU ETS) and plant energy", 4, 2),
    ]
    return pd.DataFrame(R, columns=["id", "category", "risk", "likelihood", "impact"]).assign(
        score=lambda d: d.likelihood * d.impact).sort_values("score", ascending=False)


if __name__ == "__main__":
    main()
