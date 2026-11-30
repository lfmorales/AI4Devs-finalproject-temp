## Why

The margin of a flight knows four terms today: `margen = ingreso − coste de medios − extraprima − coste de plataforma` (`backend/app/domain/services/flight_margin.py:134`). The control desk that Operations keeps outside the application (the campaign engine, `motor-campanas`) also charges a campaign a **fixed cost** per month (`ObjetivoMes.coste_fijo`), an **extra cost per thousand delivered impressions** (`ConfigCampana.coste_extra_cpm`, for example the activation of an audience in the DSP) and, for some campaigns, a **rebate that departs from the group's scale** (`ConfigCampana.rebate_pct`). None of them can be recorded in AdOps360, so its margin is overstated wherever a campaign carries one, and the rebate of an exempted campaign is priced, and accrued on the counter, as if it were not. The business confirmed on 2026-11-27 how each of the three enters the margin, the snapshot and the review; this change implements them so that the desk's figures can be read in AdOps360 alone.

**Phase 2** per `docs/product-description.md` §6: it extends the immutable month-end snapshot of `closing-snapshot` and the billing review of `committed-billing-and-review` with the costs and the rebate exception they freeze. `desk-alerts` (target margin, measurement campaigns, formats and KPI thresholds) follows it as a separate change.

## What Changes

- **Fixed cost of a campaign month.** Operations records, per campaign and calendar month, an amount in euros with a mandatory concept, its author and its moment. Rows are only added and the latest of a campaign month is in force. It is charged whole to the margin of that month from the moment it is recorded, whatever was delivered (the engine pro-rates it by delivery; AdOps360 does not). On the flight it is split between the campaign's flights of that month that have started, in proportion to their contracted revenue (contracted volume × sale CPM), to the cent, with the remainder cents given by largest remainder; in equal parts when every one of them has a sale CPM of 0. A campaign month whose flights have not started shows nothing yet. In a month that holds a closing header the fixed cost cannot be written (409 `month_closed`), and a flight frozen by a later closing takes no part of it.
- **Extra cost per thousand.** Operations records, per campaign, a rate in euros per thousand delivered impressions, with a mandatory concept, its author and its moment; the latest is in force. The extra cost of a flight is its delivered impressions (never OTS) / 1000 × that rate, rounded once, like the platform cost. It is only for a cost the DSP does not already include in its own cost; the specification and the help text of the screen say so.
- **Campaign rebate exception.** Operations records, per campaign and with a mandatory reason, «sin extraprima» (no rebate) or a fixed rate, and chooses whether the campaign's billing adds to its annual counter; a third mode returns the campaign to the scale. Rows are only added and the latest is in force. An exempted flight is not priced by the ladder: its rebate is zero or its base × the fixed rate, recorded at a new step 0, and its counter advances by its base or does not move.
- **BREAKING: the margin has six terms.** `margen = ingreso − coste de medios − extraprima − coste de plataforma − coste extra − coste fijo`. «Margen negativo», the margin percentage and every total follow it. Flights without any of the three keep every figure they have today.
- **The closing freezes them.** The snapshot holds each flight's extra cost and share of the fixed cost, and `applied_rates` the extra rate and the rebate exception in force. A closed flight is read from them; «Cambió tras el cierre» computes the current margin with the frozen extra rate and the frozen fixed cost share. The extra cost and the exception edited after a closing affect only flights not frozen. Snapshots of months closed before this change hold zero for both costs.
- **An edit returns the campaign to pending review.** A fixed cost reopens the review of its month; an extra cost or an exception reopens every month of the campaign that holds a flight not frozen. Each edit takes the closing's lock of the months it touches.
- **Routes**: `POST /margin/campaigns/{campaign_id}/fixed-costs`, `POST /margin/campaigns/{campaign_id}/extra-costs` and `POST /margin/campaigns/{campaign_id}/rebate-exceptions` for operations; `GET /margin/campaigns/{campaign_id}/costs` for operations and finance. `GET /margin` adds the two costs at every level and the extra rate and the exception to the rates of a flight. `ACCESS_MATRIX` and `identity/access-matrix` change first. Business and trading never receive any of them.
- **Names.** The specification fixes the equivalence of the engine's names with AdOps360's, so that «coste interno» (the engine) is read as the platform cost and «coste de plataforma» (the engine) as the media cost.
- **Documentation**: `docs/product-description.md` (§4, §5, §5.9, §5.12, §6 and §8) and `openspec/config.yaml` with this specification; `readme.md` and `docs/deploy.md` after the implementation.

## Capabilities

### New Capabilities

- `finance/campaign-costs`: the fixed cost of a campaign month and the extra cost per thousand of a campaign, how they are recorded, split between flights, frozen and reopened, and the equivalence of names with the campaign engine.
- `finance/rebate-exception`: the rebate exception of a campaign, its three modes, its effect on the rebate and on the annual counter, and how it is frozen.

### Modified Capabilities

- `finance/margin-calculation`: the margin, «Margen negativo», a line without a price and the check of a closed flight include the extra cost and the fixed cost; a closed flight reads both from its snapshot.
- `finance/margin-reporting`: every level carries the extra cost and the fixed cost; a flight's rates carry the extra rate and the exception; the margin screen shows and edits them.
- `finance/rebate-accrual`: the counter, the order of attribution, the running flight and the bases of the two commitments give way to a campaign exception; the closing freezes the costs and the exception.
- `finance/rebate-schedule`: a campaign exception is resolved before the ladder, at step 0.
- `finance/monthly-review`: a fixed cost, an extra cost and an exception return the campaign to pending review.
- `identity/access-matrix`: the four new routes and their roles; business and trading receive none of the three.

## Impact

- Backend: the margin domain (`flight_margin.py`, `margin_totals.py`, `priced_flights.py`, `closed_flight.py`, `rebate_engine.py`, `FlightFacts`, `FlightEconomics`, `FlightMargin`, `MarginTotals`, `ClosedFlightSnapshot`, `ClosedDeliveryCheck`, `RebateFlight`, `LadderStep`), a new allocation function for the fixed cost, the closing and its repositories, `MarginQueryService`, the review's reopening, three Alembic migrations (the three tables; the columns of `applied_rates` and `closed_flight_snapshots`; the causes of `campaign_period_reviews`), a new service and repository for the costs, the margin router and its schemas.
- API: `GET /margin` adds `extra_cost` and `fixed_cost` at every level, `extra_rate` and `rebate_exception` to a flight's `rates`, `extra_cost_difference` to `delivery_change`, and `rebate_step` may be 0; four new routes.
- Frontend: two columns and the costs dialog of the margin screen, with the help text of the extra cost and the label of an exempted rebate.
- Tests: the domain, closing, margin and review tests; the acceptance tests keep every figure (the sheets carry none of the three); the access matrix.
- E2E: a flow that records the three, reads the margin, reviews, closes and reads the frozen figures; trading and business are refused.
- Data: no backfill; closed months keep their figures.

## Non-goals

- Target margin, measurement campaigns, formats and KPI thresholds: `desk-alerts`.
- Pro-rating the fixed cost by delivery, as the engine does, or by elapsed days.
- Validity dates on any of the three: the latest row is in force, and a closed month is protected by its snapshot.
- A fixed cost per line or per flight, an extra cost per line, or several fixed costs of one campaign month added together.
- Restating, reopening or recomputing a closed month, or reopening the review of another campaign whose rebate moves because an exception changed its counter.
- Subtracting the DSP data costs (`data_cost_reported` stays a flag) or detecting that an extra cost duplicates one the DSP already charges.
- The billing CSV: the three move the margin, not the billing, and its columns do not change.
- Any of the three on business or trading screens.
