## Context

See `proposal.md` (Why). The current state that shapes the approach:

- **One function prices every unfrozen flight.** `price_flights` (`backend/app/domain/services/priced_flights.py:13-69`) runs the rebate engine on `rebate_base(facts)`, resolves the platform rate (`:49-54`) and calls `calculate_flight_margin`; the closing (`margin_closing_service.py:80-92`) and the reads (`margin_query_service.py:63-77`) both call it, so a pending-close figure is the figure the closing freezes. The reads price every unfrozen flight of each year involved, whatever the filters (`margin_query_service.py:63-77`).
- **The margin has four terms**: `margin = revenue − media_cost − rebate − platform_cost` (`flight_margin.py:134`), the platform cost on the real delivered impressions (`:133`). Totals add rounded amounts (`margin_totals.py:36-136`). A flight not started carries no amounts and `GET /margin` leaves it out (`flight_margin.py:107-111`).
- **The rebate engine** resolves the ladder per flight (`rebate_ladder.py:40-64`), derives the counter from the resolution (`rebate_engine.py:15-18`), charges brackets (`:21-39`) and advances the position of closed flights only (`:69-77`). The opening of a year is the latest `position_after` of each counter (`sqlalchemy_margin_repositories.py:461-483`). `applied_rates.ladder_step` is checked against `(1, 2, 3, 4, 5, 6, 8)` (`models/margin.py:118`).
- **A closed flight is read from its snapshot** (`closed_flight.py:68-98`) and checked against its current delivery with the frozen rebate and platform rate (`:101-142`). `applied_rates`, `closed_flight_snapshots`, `flight_billing_adjustments` and `campaign_period_reviews` are append-only through `reject_append_only_change()`. The migration head is `f1c6d2b84a57`.
- **The facts of a flight come from one query** (`_flight_facts_query`, `sqlalchemy_margin_repositories.py:165-250`), shared by the closing and the reads; the adjustment in force is joined by highest id.
- **The latest-row pattern exists twice**: `platform_rate_settings` (`models/margin.py:84-110`, read oldest first and overwritten, `sqlalchemy_margin_repositories.py:127-146`) and `flight_billing_adjustments` (`:274-299`).
- **The review reopens inside the edit's transaction** (`billing_adjustment_service.py:59` and `:77`; `sqlalchemy_review_repository.py:36-60`). Its check `ck_campaign_period_reviews_flight_with_edit` (`models/margin.py:317-320`) requires a flight exactly for the causes `adjustment`, `carryover` and `carryover_billable`, so a cause outside that list must name none.
- **The month lock** is `pg_advisory_xact_lock(4242, year * 100 + month)` (`sqlalchemy_margin_repositories.py:58` and `:623-627`).
- **A closed month is one that holds a closing header** (`models/margin.py:159-178`); the carry-over already refuses one with 409 `month_closed`.
- **A largest-remainder split exists** for volumes (`volume_distribution.py:6-26`).
- **`ACCESS_MATRIX`** (`backend/tests/api/test_route_protection.py:88`) is checked route by route; `test_the_margin_routes_are_the_four_of_this_change` (`:158`) pins the `/margin` routes.

## Goals / Non-Goals

**Goals:**
- The split of the fixed cost, the extra cost, the six-term margin and the exception's effect on the rebate and the counter are pure domain functions, tested without a database, and the closing and the reads keep going through `price_flights`.
- The three new tables are append-only in the database, like the other tables of financial facts.
- The access matrix and its test change before any route exists.
- A flight without any of the three gives exactly the `FlightMargin` it gives today, field by field, apart from the new fields at zero.

**Non-Goals:**
- Changing the ladder, the brackets, the counters' keys or the opening positions.
- Recomputing a fixed cost split once its month is closed.

## Decisions

### 1. The split of the fixed cost is a domain function called by `price_flights`

A pure function `split_fixed_cost(amount: Decimal, shares: Sequence[FixedCostShare]) -> dict[int, Decimal]` in a new `backend/app/domain/services/fixed_cost.py`, where `FixedCostShare` holds `flight_id`, `flight_start` and `contracted_revenue`. It works in whole cents: each share is the floor of `cents × weight / total_weight`, and the cents left go one by one by largest remainder, then earliest `flight_start`, then lowest flight id, like `distribute_volume_by_days`. With a total weight of zero every weight is one. The weight is `flight_revenue(contracted, cpm)` (`flight_margin.py:21-26`), the flight's contracted revenue already rounded, so that the split reads the figure the screen shows.

`price_flights` groups the started flights it receives by `campaign_period_id` and calls it once per campaign period with a fixed cost above zero, leaving out the flights whose month holds a closing header (they take 0.00). The reads price every unfrozen flight of the year and the closing every ended unfrozen flight of the month, and the review gate guarantees that every flight of a campaign month has ended before its first closing, so both see the same set and the pending-close split is the frozen one.

*Alternatives*: splitting by contracted volume (rejected by the business: OTS and impressions do not add up); keeping the fixed cost at the campaign level outside the flights (rejected: the margin of a flight, a line and the campaign must add up, and the snapshot is per flight); computing the split in SQL (rejected: the rule could not be tested in the domain).

### 2. The extra cost and the six-term margin

`FlightFacts` gains `campaign_period_id`, `month_closed: bool`, `fixed_cost: Decimal` (the fixed cost in force of its campaign month), `fixed_cost_id: int | None`, `extra_rate: Decimal`, `rebate_exception: RebateException | None` and `rebate_exception_id: int | None`, with no default in the domain (the test builders default them to zero and none). `FlightEconomics` gains `extra_rate` and `fixed_cost` (the flight's part). `calculate_flight_margin` computes `extra_cost = round_amount(delivered_impressions / 1000 × extra_rate)` and `margin = revenue − media_cost − rebate − platform_cost − extra_cost − fixed_cost`; `below_cost` and `margin_pct` follow. `FlightMargin` and `MarginTotals` gain `extra_cost` and `fixed_cost`, summed by `total_flights` and `total_lines`.

### 3. The exception in the rebate engine

A value object `RebateException` (`mode: RebateExceptionMode`, `rate: Decimal | None`, `counts_towards_counter: bool`) in `backend/app/domain/value_objects/rebate.py`; `schedule` is never passed to the engine, since it means no exception. `RebateFlight` gains `exception: RebateException | None`. `calculate_rebates` still resolves the ladder for every flight, only to derive its counter key, and then, for an exempted flight, replaces the charge: no brackets, a rebate of zero or `revenue × rate`, `effective_rate` the rate or zero, `step` a new `LadderStep.CAMPAIGN_EXCEPTION = 0`, no schedule, source year or zero reason, and `position_after = position_before + revenue` only when it counts. The positions dict advances in the same way, so the flights after it on the counter price from the position it leaves. `FlightRebate` gains `exception`.

*Alternatives*: a separate counter for exempted campaigns (rejected: the business asked whether it adds to the counter it already accrues on, its group's or its agency's, not for a new one); a 0 % schedule per campaign (rejected: schedules are per group or agency with validity, and it would not express «does not count»); step 9 (rejected: the exception is resolved before the ladder, so 0 reads in order).

### 4. Three append-only tables; the latest row wins

- `campaign_fixed_costs`: `id`, `campaign_period_id` (FK to `campaign_periods`, the campaign × month grain; indexed with `id`), `amount` `Numeric(18,2)` with `amount >= 0`, `concept` `Text` with `length(btrim(concept)) > 0`, `created_by` (FK `users`), `created_at`.
- `campaign_extra_costs`: `id`, `campaign_id` (FK, indexed with `id`), `rate_per_thousand` `Numeric(18,6)` with `>= 0` (the precision of the platform rate), `concept` as above, `created_by`, `created_at`.
- `campaign_rebate_exceptions`: `id`, `campaign_id` (FK, indexed with `id`), `mode` (check: `schedule`, `none`, `fixed_rate`), `rate` `Numeric(7,6)` with `rate BETWEEN 0 AND 1` and `(mode = 'fixed_rate') = (rate IS NOT NULL)`, `counts_towards_counter` `Boolean` with `(mode = 'schedule') = (counts_towards_counter IS NULL)`, `reason` not blank, `created_by`, `created_at`.

Each gets the existing append-only trigger. `_flight_facts_query` joins the row in force of each by highest id (a lateral subquery, like the adjustment), and whether the flight's month holds a closing header; a latest exception in mode `schedule` reaches the domain as none.

*Alternatives*: columns on `campaigns` and `campaign_periods` (rejected: the business asked for every edit with its author and date); validity dates (rejected by the business: the snapshot protects a closed month).

### 5. The closing freezes them

`applied_rates` gains `extra_rate` `Numeric(18,6) NOT NULL DEFAULT 0` and `campaign_rebate_exception_id` (FK, nullable), its ladder check gains `0`, and a check pairs them: `(ladder_step = 0) = (campaign_rebate_exception_id IS NOT NULL)`. `closed_flight_snapshots` gains `extra_cost` and `fixed_cost` `Numeric(18,2) NOT NULL DEFAULT 0` and `campaign_fixed_cost_id` (FK, nullable; set when the flight took a part of a fixed cost row). Adding a column with a constant default does not rewrite or update the existing rows, so the append-only trigger does not fire and legacy rows read zero, which were their costs. `snapshot_of` and `AppliedRateRepository.save` copy them from the `PricedFlight`; `FrozenRates` gains `extra_rate` and `rebate_exception`.

`margin_from_snapshot` returns the two costs. `check_closed_delivery` takes the frozen extra rate beside the platform rate, computes the current extra cost on the current impressions, keeps the frozen fixed cost, and `ClosedDeliveryCheck` gains `extra_cost_difference`.

### 6. Writes: a service, the month locks and the reopening

A new `CampaignCostService` in `backend/app/application/services/campaign_cost_service.py`, with its transaction port in `backend/app/domain/repositories/campaign_cost_repository.py` and its SQLAlchemy implementation:

- `record_fixed_cost(campaign_id, year, month, amount, concept, user)`: campaign exists (404 `campaign_not_found`), campaign period exists (404 `campaign_month_not_found`), take the month lock, month holds no closing header (409 `month_closed`, the carry-over's code and check), insert, reopen the review of that campaign period.
- `record_extra_cost(...)` and `record_rebate_exception(...)`: campaign exists; read the months in which the campaign has a flight not frozen; take their locks in ascending order (the closing takes one lock, so ascending order cannot deadlock with it or with another such edit); read the months again under the locks, since a closing may have frozen one meanwhile; insert; reopen the review of each of those campaign periods.
- `costs(campaign_id)`: the read of `GET /margin/campaigns/{campaign_id}/costs`, with the authors' names through `AuthorNames` (`author_names.py:10-13`).

`ReviewCause` gains `fixed_cost`, `extra_cost` and `rebate_exception`, and a property `names_a_flight` true only for the three billing causes. The check `ck_campaign_period_reviews_cause` gains the three values; `ck_campaign_period_reviews_flight_with_edit` is unchanged, since it already requires no flight for any other cause. A function beside `reopen_review_if_reviewed` reopens a campaign period without a flight, on the session of the edit.

### 7. Routes and schemas

`backend/app/presentation/routers/margin.py` gains `GET /campaigns/{campaign_id}/costs` (`require_roles(OPERATIONS, FINANCE)`) and `POST /campaigns/{campaign_id}/fixed-costs`, `/extra-costs` and `/rebate-exceptions` (`require_roles(OPERATIONS)`), under the `/margin` prefix, whose errors are already code and message. Amounts and rates are `StrictDecimal` in requests and `DecimalString` in responses, like the rebate schedules and the platform rates. `FlightMarginResponse`, `TotalsResponse`, `AppliedRatesResponse` and `DeliveryChangeResponse` gain the fields of `finance/margin-reporting`, each with a description that `test_response_schema_descriptions.py` checks. `ACCESS_MATRIX` gains the four entries before the routes exist; `test_the_margin_routes_are_the_four_of_this_change` becomes the eight of `identity/access-matrix`.

### 8. Screens

The margin screen adds «Coste extra» and «Coste fijo» to `Figures.tsx`, the exception's label beside the rebate of a flight, and a new `frontend/features/margin/CostsDialog.tsx` opened from each campaign, with the three forms for `operations` only and the help text of the extra cost in `messages.ts`. `frontend/lib/api/margin.ts` gains the types and the four calls. No screen computes a figure; `no-arithmetic.test.ts` keeps guarding it.

### 9. Acceptance and comparison with `HEAD`

The private sheets carry none of the three, so the acceptance tests keep every expected value; only `flight_facts` (`backend/tests/fixtures/flight_inputs.py`) defaults the new fields. As in `equativ-deals` and `committed-billing-and-review`, a random comparison against `HEAD` checks that tens of thousands of random flights without costs or exception give the same `FlightMargin` and `FlightRebate`, field by field, the new fields being zero or none.

### 10. Reports

As in the previous changes, the reports go to `docs/reports/`, not to `specs/<change-name>/reports/` as `openspec/config.yaml` says.

## Risks / Trade-offs

- [The fixed cost of a running month moves between its flights as they start] → Intended: the split is over the flights that have started, and the figure is provisional until the closing.
- [A committed flight that under-delivers still carries its part on its contracted revenue] → Intended: the split reads the contract, not the billing, so that it does not move with the delivery.
- [A fixed cost of a month whose flights never start is never shown] → It stays in `GET /margin/campaigns/{campaign_id}/costs`; the dialog shows it.
- [A flight registered after the closing takes no part, and its campaign month cannot record a new fixed cost] → Intended: the closed month is protected by its snapshot; a correction is settled outside the application, as any change after a closing.
- [An exception that counts, or stops counting, moves the rebate of later flights of other campaigns of the group without reopening their review] → The same trade-off as an adjustment (`finance/billing-adjustment`): their figures stay provisional until the closing, which prices them all again.
- [An extra cost can repeat a cost the DSP already charges] → The specification and the help text say what it is for; nothing detects it.
- [An extra cost or an exception takes several month locks] → Taken in ascending order and re-read under the locks; a campaign spans a few months.
- [Every test that builds facts, economics, snapshots or rebate flights by hand needs the new fields] → The builders default them; the domain constructors take them without default, so a forgotten one fails at once.

## Migration Plan

1. Three migrations after `f1c6d2b84a57`: the three tables with their checks and triggers; the columns and checks of `applied_rates` and `closed_flight_snapshots`; the causes of `campaign_period_reviews`. None refuses existing rows; legacy rates and snapshots read zero costs and no exception. Each downgrade drops what it added, and the third refuses to run while a review event holds one of the new causes.
2. Development: `e2e/scripts/reset-data.sh`; the demo seed records no fixed cost, extra cost or exception, so its figures do not move.
3. Rollback: downgrade the three migrations and redeploy the previous image; the costs, the exceptions and the reopenings they caused are lost, and snapshots written meanwhile lose their two costs, whose margins already include them.
