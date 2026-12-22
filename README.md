# Resilient chocolate supply chain: stochastic network optimisation

How should a mid-sized chocolate maker buy, make and ship when two countries grow half the world's cocoa? This project models the full chain, from West African farms to shops in the EU, India and the Gulf, and tests three sourcing strategies against real shocks.

![Annual cost of each strategy by scenario](images/strategy_by_scenario.png)

## Business challenge

Côte d'Ivoire and Ghana grew about 49% of the world's cocoa in 2023/24. That season their output fell 25% and 31%, and cocoa futures hit a record US$12,931 per tonne in December 2024. The cheapest network in a normal year depends heavily on one of those countries, so the question is what protection costs and how much it buys.

## Data

Public sources: ICCO (production, stocks), UN Comtrade (bean imports), IMF via FRED (prices), Drewry (container freight), Indian and EU tariff schedules, the GLEC framework (ship emissions) and OpenStreetMap road distances through OSRM.

The company, "CocoaCo", is hypothetical. Its demand, capacities and unit costs are assumptions. Every input is tagged as sourced, derived or assumed in `outputs/parameters_and_sources.csv`, and the main assumptions are sensitivity-tested.

## Method

- Two-stage stochastic mixed-integer programme in Python (PuLP, CBC solver) with about 1,000 variables
- Five scenarios: base, West African crop shock, Red Sea closure, both together, carbon-price spike
- Pareto frontier of cost against CO2e, using the ε-constraint method
- Shortest sea routes with canals open and closed, and optimal sailing speed
- Capacitated vehicle routing for ten Indian distribution centres
- Out-of-sample tests, tornado sensitivity analysis and 66 automated validation checks, all passed

## Key findings

| Strategy | Normal year (US$m) | Expected (US$m) | Worst case (US$m) |
|---|---|---|---|
| Speculative: all spot buying | 706 | 855 | 1,451 |
| Hedge: all forward, every facility open | 727 | 766 | 928 |
| **Flexible (recommended)** | **725** | **759** | **899** |

- **Resilience is cheap insurance.** The flexible design costs US$19m more in a normal year and cuts the worst case by US$552m.
- **Bean price matters most.** Beans are 76% of cost and ocean and local freight only 3.2%.
- **Lower emissions cost little.** Renewable power for the plants halves modelled CO2e for about US$3m a year. This covers plant energy and freight, not farm emissions.
- **Consolidated trucking pays.** Four multi-drop trucks serve ten cities with 41% fewer kilometres and 42% lower cost than direct delivery.

![Effect of buying more cocoa forward](images/forward_cover.png)

![Optimal weekly truck routes from the India plant](images/truck_routes.png)

## Recommendation

Buy 75-100% of the next twelve months' beans forward, cap any one origin at 50%, expand the Indian plant and move both plants to renewable power.

## Limitations

Scenario probabilities are judgement-based, planning is annual, and city population stands in for demand in the truck routing. The full list is in section 11 of the report.

## Repository structure

```
├── Cocoa_Supply_Chain_Analysis.ipynb   # Walkthrough with code, outputs and interpretation
├── cocoa_network_model.py              # Network and strategy optimisation model
├── kraljic_and_routes.py               # Kraljic matrix, sailing speed and vehicle routing
├── report_figures.py, flows_diagram.py # Diagrams and risk scoring
├── data/                               # Comtrade, IMF price series, cached road distances
├── outputs/                            # Result tables, including all inputs with sources
├── reports/                            # Full report (36 pages) and 10-slide summary
└── images/                             # Charts from the report
```

## How to run

```
pip install -r requirements.txt
python cocoa_network_model.py
python kraljic_and_routes.py
python report_figures.py
```

Run from the repository root. A clean re-run reproduces the strategy and routing results above. PuLP is pinned to 2.9.0.

## Tech stack

Python · PuLP (CBC) · searoute · OSRM

MBA coursework in Supply Chain Analytics, CHRIST (Deemed to be University), December 2026.
