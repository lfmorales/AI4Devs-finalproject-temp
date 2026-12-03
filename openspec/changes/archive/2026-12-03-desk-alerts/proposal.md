## Why

`desk-costs` brought the control desk's costs into the margin, but Operations still keeps the desk's two warnings outside AdOps360: a campaign whose margin falls short of the margin it is expected to earn, and a running line whose clicks, viewability or completed views fall short of the minimum the buyer expects. Today both are read by hand from the campaign engine (`motor-campanas`) and from the DSPs' consoles. The business confirmed the target margins, the quality thresholds, the measurement campaigns, the levels at which each value can be set and the screens on 2026-11-30; this change implements them so that the desk's warnings can be read in AdOps360 alone, on the figures it already computes.

**Phase 2** per `docs/product-description.md` §6: it is the second half of the control desk model that `desk-costs` started, and it extends the immutable month-end snapshot of `closing-snapshot` with the target margin it freezes.

## What Changes

- **Target margin.** Every flight has a target margin in percentage points, resolved line first, then campaign, then the default of its channel's family: 40 % for Display (`Directo` and `Deal`), 25 % for `DOOH` and 25 % for `CTV`. It is compared with the flight's total margin (the six-term margin, which includes the platform cost) as a percentage of revenue. It is evaluated on every flight that has started, on its billable margin to date, provisional while it runs. It is not evaluated with revenue of zero or below, with less than 5,000 delivered in the unit of the channel (OTS in DOOH), or on a measurement campaign. A line, a campaign and the totals are compared with the target of their evaluated flights, weighted by revenue.
- **Margin before the platform cost.** Every level of the margin also carries the margin without the platform cost and its percentage, for reading only: the target is always compared with the total margin.
- **Quality thresholds.** Every running flight of the daily status is checked for CTR (clicks / impressions), viewability (viewable / measurable impressions) and VTR (completed views / impressions), from the flight's start to D-1, against thresholds resolved line first, then campaign, then the default of the format's kind. The initial defaults are CTR 0.40 % and viewability 65.00 % for display formats, and CTR 0.10 %, viewability 65.00 % and VTR 75.00 % for video formats. Which metrics apply depends on the channel and on the format's kind: CTR and viewability on `Directo` and `Deal`, VTR on video formats and on every `CTV` line (with the video value), nothing on `DOOH`. No threshold is evaluated on fewer than 5,000 units of its denominator.
- **Measurement campaigns.** A campaign can be marked as a measurement campaign. Its costs, revenue and margin are still reported, but it carries no warning, neither of quality nor of margin, and it stays out of the warning counts and of the weighted target.
- **Every value, at every level, is only added.** Each default, campaign or line value is a new row with its author and its moment, and the latest row of each key is in force. A campaign or line value can be set back to «Volver al valor heredado». The source of each resolved value (line, campaign or default) is shown. None of these values moves an amount, so none reopens the monthly review or takes the month lock.
- **The closing freezes the target margin.** A closed flight keeps its target margin, its source and its campaign's measurement flag in `applied_rates`, and its warning is read from them. A value edited after a closing moves only flights not frozen. The thresholds are not frozen, because quality is only evaluated on running flights. Months closed before this change have no target margin and show no margin warning.
- **Formats have a kind.** `formats.kind` (`display` or `video`) is added. The migration classifies `Vídeo` and `Video` as `video` and every other format as `display`.
- **Equativ measurable impressions.** The Equativ report adds `notMeasurableImpressions`, and the measurable impressions of a row are its impressions minus its not-measurable impressions. Days stored before this change keep zero measurable impressions. A flight with a day whose viewable impressions exceed its measurable impressions shows its viewability as «Sin datos de medición» until that day is ingested again.
- **Routes**: `GET /targets/defaults` and `GET /targets/campaigns/{campaign_id}` for operations and finance; `POST /targets/defaults/target-margins`, `POST /targets/defaults/quality-thresholds`, `POST /targets/campaigns/{campaign_id}/target-margins`, `POST /targets/campaigns/{campaign_id}/quality-thresholds` and `POST /targets/campaigns/{campaign_id}/measurement` for operations. `GET /margin` adds the target margin, its source, its check and the margin before the platform cost at every level. `GET /campaign-status` adds the quality checks and the measurement flag for its four roles, with no money field. `ACCESS_MATRIX` and `identity/access-matrix` change first. Business and trading never receive a target margin.
- **Screens**: the quality checks on «Estado diario», with their value, threshold and source, and the rows with a warning first; the target margin and its warning on «Margen» only; a new screen «Objetivos y umbrales» for the defaults; and a dialog «Objetivos y avisos de la campaña», opened from the campaign on «Margen» and, for any campaign, started or not, from a campaign selector on «Objetivos y umbrales», for the values of the campaign and its lines and for the measurement flag.
- **Documentation**: `docs/product-description.md` (§5, §6 and §8) and `openspec/config.yaml` with this specification; `readme.md` and `docs/deploy.md` after the implementation.

## Capabilities

### New Capabilities

- `finance/target-margin`: the target margin of a flight, how it is resolved and checked, which flights are evaluated, and the weighted target of a line, a campaign and the totals.
- `campaign/quality-alerts`: the quality thresholds, which metrics apply to which line, how they are resolved and evaluated, and how the daily status shows them.
- `campaign/alert-settings`: how the target margins, the thresholds and the measurement flag are recorded, stored, read and edited, at the default, campaign and line levels, with their initial defaults, their history and their screens.

### Modified Capabilities

- `campaign/daily-status`: every row carries its quality checks and its campaign's measurement flag, and the rows with a quality warning are ordered with the flagged rows.
- `finance/margin-reporting`: every level carries the target margin, its check and the margin before the platform cost; the margin screen shows them.
- `finance/rebate-accrual`: the closing freezes the target margin, its source and the measurement flag of every flight it covers.
- `delivery/delivery-ingestion`: the Equativ report asks for `notMeasurableImpressions` and a row's measurable impressions come from it.
- `masters/commercial-masters`: a format carries its kind.
- `identity/access-matrix`: the seven new routes and their roles; business and trading receive no target margin.

## Impact

- Backend: a new domain module for settings resolution, the target check and the quality evaluation; `FlightFacts`, `FlightMargin`, `MarginTotals`, `FrozenRates`, `margin_totals.py`, `MarginQueryService`, the closing and `AppliedRateRepository`; `_flight_facts_query` and the campaign status repository; the Equativ client; `FormatRecord`, `load_masters` and the seeds; a new service, repository and router for the settings; three Alembic migrations (the format kind; the three settings tables with their initial defaults; the columns of `applied_rates`).
- API: seven new routes; `GET /margin`, `GET /campaign-status` and `GET /masters/formats` add fields; nothing is removed.
- Frontend: the quality chips and the «Medición» label of «Estado diario», the target columns and labels of «Margen», a new page «Objetivos y umbrales» and a new dialog.
- Tests: the domain, closing, margin, status, ingestion and access-matrix tests; the acceptance tests keep every figure (the target adds no amount); a random comparison against `HEAD`, with a mutation, for the closing and for `GET /margin`.
- E2E: a flow that sets values at the three levels, reads the warnings on both screens, marks a measurement campaign, closes a month and reads the frozen target; business and trading are refused.
- External: two real calls to Equativ, each only after asking the user: one report to verify `notMeasurableImpressions` before deploying, and one repeated ingestion of the months with running Deal flights.
- Data: closed months keep every figure and show no target; Equativ days stored before the change keep zero measurable impressions until they are ingested again.

## Non-goals

- Notifications by email, Teams or any channel outside the screens; a warning is something read on a screen.
- Warnings on pacing, frequency, reach or any metric other than the margin, CTR, viewability and VTR.
- Quality checks on flights that have ended, on closed months, or on a window other than the flight's start to D-1; freezing the thresholds.
- Validity dates on any value: the latest row is in force, and a closed month is protected by its snapshot.
- Values per flight or per month; a target per channel inside one campaign (the campaign value applies to all its lines, and a line value to that line).
- Editing a format's kind or a channel's family through the API.
- The margin-threshold approval of commercial offers (Phase 3).
- Any target margin, target check or margin before the platform cost on a business or trading screen.
- Backfilling Equativ measurable impressions automatically: the days are ingested again with the existing `--date` run.
