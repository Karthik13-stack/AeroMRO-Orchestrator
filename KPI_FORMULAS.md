# KPI formulas

> **These are illustrative counterfactual estimates driven by editable assumptions, not measurements.** All figures are synthetic. The same formulas are shown beside every value on the *Audit and KPIs* page and implemented in `backend/app/services/kpi.py`.

Parameters live in the `fleet_cost_params` table and are editable in the UI (`PUT /api/cost-params`; values must be finite and >= 0, probabilities <= 1).

| Parameter | Default | Meaning |
|---|---|---|
| `aog_cost_per_hour` | 15,000 USD/h | cost of one hour of unplanned Aircraft-On-Ground |
| `unplanned_aog_hours` | 96 h | typical duration of an unplanned AOG for this failure class |
| `p_aog_advisory` / `p_aog_caution` / `p_aog_warning` | 0.15 / 0.40 / 0.75 | probability the issue becomes AOG if ignored, by severity |
| `labour_rate` | 95 USD/h | planned labour |
| `parts_cost_per_ticket` | 4,200 USD | parts per ticket |
| `flight_hours_per_day` | 8 | utilisation |
| `cycles_per_day` | 4 | utilisation (used by the logistics deadline check) |

For each proposal that reached a **work ticket**, with `p` the probability for its severity and `planned_hours` the **hangar slot duration** (8 h if no slot):

```
AOG events avoided        = sum( p )
AOG hours avoided         = sum( p * max(0, unplanned_aog_hours - planned_hours) )
Gross AOG cost avoided    = AOG hours avoided * aog_cost_per_hour
Planned cost              = sum( planned_hours * technicians * labour_rate + parts_cost_per_ticket )
Cost saved                = Gross AOG cost avoided - Planned cost
Flight hours saved        = AOG hours avoided * flight_hours_per_day / 24
Cost saved per FH saved   = Cost saved / Flight hours saved        (n/a when flight hours saved = 0)
```

## Worked examples (defaults; verified by the live smoke test)

* One **CAUTION** ticket, 16 h slot, 1 technician: `0.40 * (96 - 16) = 32 h`; gross `$480,000`; planned `16 * 1 * 95 + 4,200 = $5,720`; **cost saved $474,280**.
* One **WARNING** ticket, same slot: `0.75 * 80 = 60 h`; gross `$900,000`; **cost saved $894,280**; flight hours saved `60 * 8 / 24 = 20`; **$44,714 per flight hour saved**. (This is the figure the smoke test and the story page's recorded demo show.)

## Honest limits

The probabilities are assumptions, not estimates fitted to data; the model ignores second-order effects (secondary damage, schedule disruption, parts lead times) and assumes the ticket would have prevented the AOG. Treat the output as a way to reason about trade-offs, never as a savings claim.
