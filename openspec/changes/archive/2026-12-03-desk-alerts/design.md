## Context

See `proposal.md` (Why). The current state that shapes the approach:

- **One function prices every unfrozen flight.** `price_flights` (`backend/app/domain/services/priced_flights.py:14-77`) runs the rebate engine, resolves the platform rate from a `PlatformRates` value read once by the caller (`:52-57`), splits the fixed cost and calls `calculate_flight_margin`. The closing and the reads (`margin_query_service.py:63-77`) both call it, so a pending-close figure is the figure the closing freezes.
- **The platform rate is the precedent for a value resolved by level.** `platform_rate_settings` is one append-only table with a `level` column, one key column per level and a check pairing them (`models/margin.py:84-110`); the system row is inserted by the migration with `created_by` null (`ck_platform_rate_settings_author`); `resolve_platform_rate` resolves most specific first (`platform_rate.py`).
- **The six-term margin** is computed in `calculate_flight_margin` (`flight_margin.py:140`), with the platform cost on the real delivered impressions (`:133`). `margin_pct` is a two-decimal, half-up string with null on zero revenue (`finance/margin-calculation`). Totals add rounded amounts and count flags (`margin_totals.py:36-136`).
- **A closed flight is read from its snapshot and its `applied_rates` row** (`margin_query_service.py:80-108`, `FrozenRates` in `margin_report.py:20-40`). `applied_rates` and `closed_flight_snapshots` are append-only; adding a column with a constant default does not fire the trigger (`desk-costs`, design decision 5). The migration head is `d9b3f5a7c2e4`.
- **`FlightFacts.channel` is the channel's name** (`priced_flight.py:29`), and the channel catalogue is closed to `Directo`, `Deal`, `DOOH` and `CTV`, plus `DEMO`-prefixed channels of the demonstration data (`masters/commercial-masters`). The frontend already derives a line's default commitment from the name `Deal` (`CreateCampaignForm.tsx:42`).
- **`formats` has only `id` and `name`** (`models/masters.py:51-55`). Production holds `Display` and `Vídeo`; the development seed and the fixtures hold `Banner`, `Native` and `Video` (`seed_dev_data.py:83-89`, `tests/fixtures/master_data.py:78-82`). `load_masters` accepts only `name` for a format (`load_masters.py:33-37`).
- **The daily status aggregates in the database.** `list_running_flights` sums the delivered volume and impressions of each running flight from its start to D-1 with scalar subqueries over `(campaign_line_id, delivery_date)` (`sqlalchemy_campaign_status_repository.py:26-80`), and `CampaignStatusService` orders flagged rows first (`campaign_status_service.py:16-25`). The response has no money field for any role (`schemas/campaign_status.py:35-36`).
- **Delivery already stores the four counts.** `daily_deliveries` holds `clicks`, `measurable_impressions`, `viewable_impressions` and `video_completions` (`models/delivery.py:72-82`). Adform fills all four (`adform_delivery_client.py:223-231`). Equativ stores `measurable_impressions = 0` (`equativ_delivery_client.py:237`), as `delivery/delivery-ingestion` requires, and maps any 401 or 403, including one for a field it does not know, to `DspAuthenticationError`, which fails the whole run (`:206-207`).
- **`ACCESS_MATRIX`** (`backend/tests/api/test_route_protection.py:88`) is checked route by route, and `test_the_margin_routes_are_the_eight_of_desk_costs` (`:162`) pins the `/margin` routes.

## Goals / Non-Goals

**Goals:**
- Resolving a value, checking the target margin, weighting it at every level and evaluating quality are pure domain functions, tested without a database. The closing and the reads keep going through `price_flights`, so a pending-close target is the frozen one.
- The three settings tables are append-only in the database, like the other tables of financial facts, and their initial defaults are data inserted by the migration.
- The access matrix and its test change before any route exists.
- No amount moves: every figure of `GET /margin` and of the closing is unchanged, field by field, apart from the new fields.

**Non-Goals:**
- Freezing the quality thresholds, or evaluating quality on ended or closed flights.
- A channel attribute or an editable format kind. Changing the kind of a format that already exists is not supported, through the API or through the masters load, which rejects a file that names a stored format with another kind.

## Decisions

### 1. Three append-only settings tables, shaped like `platform_rate_settings`

- `target_margin_settings`: `id`, `level` (`default`, `campaign`, `line`), `channel_family` (only for `default`: `display`, `dooh`, `ctv`), `campaign_id` (only for `campaign`), `campaign_line_id` (only for `line`), `target_margin_pct` `Numeric(5,2)` with `BETWEEN 0 AND 100`, `created_by` (FK `users`), `created_at`. Checks: the level names exactly its key column; `target_margin_pct` is not null on a `default` row (a campaign or line row with null means «Volver al valor heredado»); `created_by` is null only on a `default` row.
- `quality_threshold_settings`: `id`, `level` (as above), `format_kind` (`display` or `video`, for `default` and `campaign`; null for `line`), `metric` (`ctr`, `viewability`, `vtr`), `campaign_id`, `campaign_line_id`, `threshold_pct` `Numeric(5,2)` with `BETWEEN 0 AND 100`, `created_by`, `created_at`. Checks: the level names its key; `NOT (format_kind = 'display' AND metric = 'vtr')`; `threshold_pct` not null on a `default` row; `created_by` null only on a `default` row.
- `campaign_measurement_settings`: `id`, `campaign_id` (FK), `measurement` `Boolean NOT NULL`, `created_by` (FK, not null), `created_at`.

Each table gets the existing append-only trigger and an index on its key with `id`. The row in force of a key is the one with the highest id. The migration inserts the eight initial defaults with `created_by` null: target margins `display` 40.00, `dooh` 25.00, `ctv` 25.00; thresholds `display/ctr` 0.40, `display/viewability` 65.00, `video/ctr` 0.10, `video/viewability` 65.00, `video/vtr` 75.00. They key on a channel family and a format kind, not on a row of `channels` or `formats`, so a fresh database whose masters are loaded after the migrations still has them.

Percentages are stored and exchanged in percentage points with two decimals, the unit of `margin_pct`, so a target reads like the figure it is compared with.

*Alternatives*: one table per level (rejected: six tables for one rule, and the platform rate already sets the shape); columns on `campaigns`, `campaign_lines` and `channels` (rejected: the business asked for every edit with its author and date); defaults keyed by `channel_id` (rejected: a database loaded by `load_masters` after the migration would have no default).

### 2. The channel family is derived from the channel's name

A pure function `channel_family(channel_name: str) -> ChannelFamily | None` in a new `backend/app/domain/value_objects/alert_settings.py` maps `Directo` and `Deal` to `display`, `DOOH` to `dooh`, `CTV` to `ctv`, and any other name, such as a `DEMO` channel, to none. A line whose channel has no family has no default target margin and no quality metric; a campaign or line value still gives it a target. The module names the channels by design, so it is the one place that does: it is not among the modules whose test forbids a channel name (`MARGIN_MODULES` of `test_margin_model_integrity.py`) but is checked there for floating point, while `resolve_setting` and `row_in_force` of `backend/app/domain/services/alert_settings.py`, which name no channel, are in `MARGIN_MODULES`.

*Alternatives*: a `channels.family` column (rejected: the catalogue is closed by specification, and every seed, fixture and `load_masters` would have to carry the same mapping by name anyway).

### 3. `formats.kind`

`FormatRecord` gains `kind` `String(8) NOT NULL DEFAULT 'display'` with a check (`display`, `video`). The migration sets `video` where `lower(name) IN ('vídeo', 'video')`. `load_masters` accepts an optional `kind` per format (`display` when absent; anything else is refused by section and position). The development seed, the fixtures and the example masters file set `Video` to `video`. `GET /masters/formats` returns it. The `Format` dataclass of `master_repository.py` gains it.

### 4. One resolution rule, two kinds of value

A frozen dataclass `SettingValue(value: Decimal | None, setting_id: int)`, the row in force of one key, where `value` None means «Volver al valor heredado». A pure function `resolve_setting(line: SettingValue | None, campaign: SettingValue | None, default: Decimal | None) -> ResolvedSetting | None` returns the first level whose row in force has a value, with its `source` (`line`, `campaign`, `default`), or None when no level has one.

A pure function `row_in_force(rows: Iterable[SettingValue]) -> SettingValue | None` returns the row with the highest `setting_id`, whatever the order of `rows`, so that the rule «the latest is in force» is written once; the repository builds `AlertSettings` with it. `AlertSettings` offers `default_target_margin(channel_name)`, which is None for a channel without a family, and `default_threshold(kind, metric)`.

- The **target margin** of a flight resolves its line's row, its campaign's row and the default of its channel's family.
- A **threshold** of a flight resolves its line's row for the metric, its campaign's row for the metric and the line's *threshold kind*, and the default of that kind and metric. The threshold kind is `video` on a `CTV` line, whatever its format, and the format's kind on any other line.

`AlertSettingsRepository.current()` reads the rows in force of the three tables once, like `PlatformRateRepository.current_rates()`, into an `AlertSettings` value (`target_margins` by line, campaign and family, `thresholds` by line and metric, campaign, kind and metric, and kind and metric, and the `measurement` flag by campaign).

### 5. The target check of a flight (Opus)

`price_flights` gains an `alert_settings: AlertSettings` argument and `PricedFlight` gains `target: ResolvedSetting | None` and `measurement_campaign: bool`, resolved there for every started flight, so the closing writes what the reads show. A new pure function `check_target(margin: FlightMargin, target: ResolvedSetting | None, measurement_campaign: bool) -> TargetCheck` in `backend/app/domain/services/target_margin.py` returns, in this order:

1. `measurement_campaign` when the campaign is a measurement campaign;
2. `no_target` when no level gives a target;
3. `no_revenue` when the revenue is zero or below (a target flight's reported revenue is not bounded below; a margin over a negative revenue would read as a positive percentage);
4. `insufficient_volume` when the delivered volume, in the unit of the channel (`FlightMargin.delivered`, OTS in DOOH), is below 5,000;
5. `below_target` when `margin_pct` (two decimals, half up, the figure the screen shows) is below the target;
6. `on_target` otherwise.

A flight is compared on its `margin_pct` and not on the exact ratio, so that a flight shown at 40.00 % is never flagged against a 40.00 % target. The check is computed at read time, from the priced flight while it is unfrozen and from its frozen target, source and flag once it is closed; it is never stored.

`TargetCheck` is a frozen dataclass with no default: `status: TargetCheckStatus` (the six values above), `target: ResolvedSetting | None` (the target applied and its source, None for `no_target`, and the target in force for every other status, `measurement_campaign` included) and `provisional: bool`, copied from `FlightMargin.provisional`, true while the flight runs and false once it has ended. `check_target` raises `ValueError` for a flight that has not started, which has no revenue to check and which `price_flights` never returns.

`price_flights(schedules, platform_rates, alert_settings, flights, as_of, opening_positions)` takes `alert_settings` as a required third argument, with no default, like `platform_rates`; the tests pass a helper holding the eight initial defaults. `AlertSettingsRepository` is a domain interface with `current() -> AlertSettings`; `MarginClosingTransaction` gains `alert_settings` and `MarginQueryService` an `alert_settings` parameter. Until task 7.4, `SqlAlchemyAlertSettingsRepository.current()` is a stub returning an `AlertSettings` with every mapping empty, marked `TODO(desk-alerts 7.4)`: it copies no default from the migration, and it changes no figure because nothing reads the target before group 9. Task 7.5 checks that `git grep -n "TODO(desk-alerts" -- backend` prints nothing.

*Alternatives*: the exact ratio (rejected: a margin of 39.996 % would show 40.00 % and still be flagged); only ended flights (rejected by the business: the warning must come while the flight can still be acted on).

### 6. The weighted target of a level, and the margin before the platform cost (Opus)

The weighted target is a value of its own, `TargetTotals`, beside `MarginTotals` and not inside it: `MarginTotals` keeps every field and default it has, and the new value has none. `total_flight_targets(flights: Iterable[tuple[FlightMargin, TargetCheck | None]])` gives a line's, and `total_target_levels(levels: Iterable[TargetTotals])` a campaign's from its lines and the totals' from their campaigns, both in `backend/app/domain/services/margin_totals.py`. They add, over the **evaluated** flights of the level (those whose check is `on_target` or `below_target`; a flight that has not started has no check, `None`, and is never evaluated), their revenue, their margin and `revenue × target_margin_pct`, each exactly. `TargetTotals` holds those three exact sums, `below_target_count`, `target_evaluated_count` and `target_check_provisional` (true when any evaluated flight's check is provisional), with no default. Its `target_margin_pct` is `Σ(revenue × target) / Σ revenue` and its `evaluated_margin_pct` is `Σ margin / Σ revenue × 100`, both two decimals half up, both null when nothing is evaluated. Its `target_check` (`LevelTargetCheck`: `below_target`, `on_target`, `not_evaluated`) is `below_target` when its `evaluated_margin_pct` is below its `target_margin_pct`, compared as rounded figures like a flight; a level with one evaluated flight therefore always agrees with it. A measurement campaign's flights are never evaluated, so they weigh nothing. `TargetTotals` and `LevelTargetCheck` sit in `backend/app/domain/services/target_margin.py` with `TargetCheck`.

`margin_before_platform_cost` is `margin + platform_cost` at every level, from the amounts already rounded, and its percentage is over revenue like `margin_pct`; both are properties of `FlightMargin` and of `MarginTotals`, so no field is added. It is never compared with anything.

*Alternatives*: the new sums as fields of `MarginTotals` (rejected: they would take no default among fields that have one, which reorders the dataclass and rewrites some eighty positional constructions for nothing); a target per campaign compared with the campaign's whole margin (rejected: a campaign may mix `Directo` at 40 % and `CTV` at 25 %, and its total must agree with its flights); the simple mean of the targets (rejected: a small flight would weigh as much as a large one).

### 7. The closing freezes the target (Opus)

`applied_rates` gains `target_margin_pct` `Numeric(5,2)` null, `target_margin_source` `String(8)` null with a check (`line`, `campaign`, `default`), a check pairing their nullity, and `measurement_campaign` `Boolean NOT NULL DEFAULT false`. `AppliedRateRepository.save` copies them from the `PricedFlight`; `FrozenRates` gains them. Legacy rows read a null target and `false`, so a flight closed before this change is `no_target`. The measurement flag is frozen because it decides the check of a closed flight; the thresholds are not, because quality is never evaluated on a closed flight.

### 8. Quality evaluation

A pure function `evaluate_quality(inputs: QualityInputs, thresholds: Mapping[QualityMetric, ResolvedSetting | None], measurement_campaign: bool) -> tuple[QualityCheck, ...]` in `backend/app/domain/services/quality.py`. `QualityInputs` holds the flight's channel name, its threshold kind, and its sums from its start to D-1: `impressions`, `clicks`, `measurable_impressions`, `viewable_impressions`, `video_completions` and `inconsistent_measurement_days` (days with viewable impressions above measurable ones).

- The metrics that apply are `ctr` and `viewability` for the `display` family, plus `vtr` when its threshold kind is `video`; `vtr` alone for `ctv`; none for `dooh` or no family; none for a measurement campaign.
- Each check has a `status`, the first that holds: `no_measurement_data` for `viewability` when `inconsistent_measurement_days > 0`, ahead of `insufficient_volume` because the measurable impressions of a day stored before they were read are zero by omission and not a real volume (a flight whose days are all of that kind reads «Sin datos de medición», not a low volume); `insufficient_volume` when its denominator (impressions for `ctr` and `vtr`, measurable impressions for `viewability`) is below 5,000; otherwise `below_threshold` or `met`. `ctr` and `vtr` are never `no_measurement_data`.
- `QualityCheck` is a frozen dataclass with no default: `metric: QualityMetric`, `status: QualityStatus`, `value_pct: Decimal | None`, `denominator: int` and `threshold: ResolvedSetting` (the value applied and its source, which the daily status shows as `threshold_pct` and `threshold_source`). `QualityStatus` has the four values above; `QualityInputs` has no default either.
- `value_pct` is the ratio in percentage points truncated to two decimals (`ROUND_FLOOR`), null for the first two statuses. A check is `below_threshold` when `value_pct` is below the threshold, which, the threshold having two decimals, is the same as comparing the exact ratio, and so a value shown is below its threshold exactly when it is flagged.
- A metric with no resolved threshold is not checked.

`list_running_flights` adds the four sums and the count of inconsistent days as scalar subqueries over the same window, and the line's channel name, format kind, campaign line id and campaign id. `CampaignStatusService` takes `AlertSettings` from the repository, resolves each threshold and calls `evaluate_quality`; a row's `quality_flag` is any check `below_threshold`, and it orders the rows with the other two flags.

### 9. Equativ measurable impressions

`METRICS` gains `notMeasurableImpressions`; `_to_delivery_row` reads it as a whole number and sets `measurable_impressions = impressions − not_measurable`, failing as a format error when the result is negative. `fake_equativ.py` reports it, defaulting to zero. Only the fake is used in this change's tests.

**Risk**: if the metric's name is wrong, Equativ answers 403 and every Equativ run fails as an authentication error. Before deploying, one real report verifies it (tasks, group 15), after asking the user.

### 10. Writes and reads of the settings

A new `AlertSettingsService` in `backend/app/application/services/alert_settings_service.py`, with its port in `backend/app/domain/repositories/alert_settings_repository.py` and its SQLAlchemy implementation. It inserts a row and answers it with the author's name (`AuthorNames`), and reads the defaults and a campaign's values with their history, latest first. It takes no month lock and writes no review event: no value moves an amount. Errors are code and message:

- 404 `campaign_not_found`; 404 `campaign_line_not_found` when the line does not belong to the campaign;
- 422 `metric_not_evaluated` when a line value names a metric that does not apply to that line (decision 8);
- 422 `validation_error` for an unknown family, kind, metric or combination (`display` with `vtr`), a percentage outside 0–100, with more than two decimals or sent as a JSON number, a null on a default, a `format_kind` on a line value or none on a campaign threshold.

A new router `backend/app/presentation/routers/targets.py` under `/targets` holds the seven routes, with `require_roles(OPERATIONS, FINANCE)` on the two reads and `require_roles(OPERATIONS)` on the five writes. Percentages are `StrictDecimal` in requests and `DecimalString` in responses. `ACCESS_MATRIX` gains the seven entries before the routes exist, and a new test pins the `/targets` routes.

The metrics that apply to a line are one pure function, `applicable_metrics(channel_name, threshold_kind) -> tuple[QualityMetric, ...]`, in `backend/app/domain/value_objects/alert_settings.py` beside `channel_family` and `threshold_kind`: `ctr` and `viewability` for the `display` family plus `vtr` when its threshold kind is `video`, `vtr` alone for `ctv`, none for `dooh` and for a channel with no family. The writes use it to refuse a line threshold (`metric_not_evaluated`), the reads to list a line's thresholds, and the quality evaluation of group 11 uses the same function.

Every write answers 201 with the row it stored: `id`, its key (`channel_family`; `format_kind` and `metric`; `campaign_id`, `campaign_line_id` and, for a threshold, `format_kind` and `metric`; `campaign_id`), its value (`target_margin_pct` or `threshold_pct`, a decimal string with two decimals, null for «Volver al valor heredado»; `measurement`), `created_by`, `created_by_name` and `created_at`. A read lists, for each key, `in_force` (the latest row, or null when it has none, a row without a value included) and `history` (every row, latest first), each row `{id, value, created_by, created_by_name, created_at}` with the author and the name null for a default of the migration. `GET /targets/defaults` answers `target_margins` (one entry per family) and `thresholds` (one per kind and metric that exists: five). `GET /targets/campaigns/{campaign_id}` answers `target_margin`, `thresholds` (the five kind and metric entries), `measurement` (`in_force` false when never recorded, and its history) and `lines`: for each line `campaign_line_id`, `line_number`, `channel`, `target_margin` and `thresholds` (one entry per applicable metric), each with `in_force`, `history` and `resolved` (`value` and `source`, or null). The `/targets` routes answer `{"code", "message"}` on a validation error like `/margin`.

### 11. Margin and status responses

`FlightMarginResponse` gains `target_margin_pct`, `target_margin_source`, `target_check`, `margin_before_platform_cost` and `margin_before_platform_cost_pct`; `TotalsResponse` gains `target_margin_pct`, `evaluated_margin_pct`, `target_check` (`below_target`, `on_target`, `not_evaluated`), `target_check_provisional`, `below_target_count`, `target_evaluated_count` and the two margins before the platform cost; `CampaignMarginResponse` gains `measurement_campaign`. `CampaignStatusResponse` gains `measurement_campaign`, `quality_flag` and `quality_checks` (`metric`, `status`, `value_pct`, `threshold_pct`, `threshold_source`, `denominator`). Each field has a description that `test_response_schema_descriptions.py` checks.

In the domain, `FlightReport` gains `target` (the `ResolvedSetting` or None) and `target_check` (a `TargetCheck`); `LineReport`, `CampaignReport` and `MarginReport` gain `target_totals` (a `TargetTotals`, from `total_flight_targets` for a line and `total_target_levels` above it), and `CampaignReport` gains `measurement_campaign`; none has a default. `MarginQueryService` reads `AlertSettings` once per request. A closed flight takes its target and its measurement flag from `FrozenRates` and an unfrozen one from its `PricedFlight`; either way `check_target` is called on the margin the report carries, so a flight whose margin is provisional has a provisional check. A campaign's `measurement_campaign` is the flag in force when the margin is read, except for a campaign whose flights in the report are all closed, which carries the flag frozen with them (true when any flight carries it): a closed month never reads a value recorded after its closing. Each closed flight of a campaign that has other flights still keeps the flag it was frozen with. The margin before the platform cost is read from `FlightMargin` and `MarginTotals`. `GET /margin` is already restricted to `operations` and `finance`, so no other role receives any of these fields; the daily status gains none of them in this group.

### 12. Screens

- «Estado diario» (`frontend/features/status/StatusTable.tsx`): a chip per check, for example «CTR 0,38 % < 0,40 % · campaña», «Visibilidad: sin datos de medición» or «VTR: volumen insuficiente (3.200 de 5.000)», and «Medición» beside a measurement campaign. The rows with a warning come first, as the server orders them.
- «Margen» (`Figures.tsx`, `Flags.tsx`): «Objetivo» with its source beside each flight's margin, «Bajo objetivo» as a flag, the weighted target and the count on each line, campaign and period, «Margen sin coste de plataforma» with its percentage, and «Medición» on a measurement campaign.
- «Objetivos y umbrales» (`frontend/app/(authenticated)/targets/page.tsx`, `frontend/features/targets/`): the eight defaults with their history, forms for `operations` only, the campaign selector that opens the dialog, a link in the navigation for `operations` and `finance`.
- «Objetivos y avisos de la campaña» (`frontend/features/targets/CampaignTargetsDialog.tsx`), opened from each campaign on «Margen» beside «Costes de la campaña» and from a campaign selector on «Objetivos y umbrales», which lists every campaign from the existing `GET /campaigns` (already open to `operations` and `finance`), so a campaign is set before any of its flights starts: the campaign's and each line's values with the resolved value, its source and its history, «Volver al valor heredado», the measurement flag, forms for `operations` only.

*Alternatives* for opening the dialog of a campaign that has not started: a campaign detail page (rejected: there is none, `frontend/app/(authenticated)/campaigns/` has only the list and the registration form, so it would be a new page and a new read); the selector reuses the page this change already builds and an existing route.

`frontend/lib/api/targets.ts` holds the types and calls; `margin.ts` and `status.ts` gain the new fields. No screen computes a figure or a check; `no-arithmetic.test.ts` keeps guarding it.

### 13. Acceptance and comparison with `HEAD`

The target adds no amount, so the acceptance tests keep every expected value. As in `desk-costs`, a random comparison against `HEAD` checks that tens of thousands of random flights give the same `PricedFlight` (closing group) and the same `GET /margin` figures (margin group), field by field, the new fields aside. Each comparison is shown to bite by a deliberate mutation in the working tree (for example the platform cost rounded half even), which must make it fail, and is then reverted.

### 14. Reports

As in the previous changes, the reports go to `docs/reports/`, not to `specs/<change-name>/reports/` as `openspec/config.yaml` says.

## Risks / Trade-offs

- [The metric name `notMeasurableImpressions` is wrong and every Equativ run fails with 403] → One real report before deploying, after asking the user; until then only the fake is used.
- [Equativ days stored before the change have zero measurable impressions and positive viewable impressions] → Viewability shows «Sin datos de medición» for any flight with such a day; one repeated ingestion of the affected months, after asking the user, clears it.
- [The running fixed cost split makes an early flight's margin look worse] → The 5,000 minimum and the provisional label; the figure is the one the screen already shows.
- [A level's `evaluated_margin_pct` differs from its `margin_pct` when some flights are not evaluated] → Both are returned, and the screen shows what was compared with the target.
- [A rename of a channel, or a new one, would have no family and lose its default target and its quality checks] → The catalogue is closed by specification; a test pins the four names, and another fails when the seeds, the fixtures or the example masters file hold a channel other than `DEMO` without a family (tasks, 4.3).
- [Every test that builds `PricedFlight`, `FrozenRates` or status figures by hand needs the new fields] → The builders default them; the domain constructors take them without default, so a forgotten one fails at once.

## Migration Plan

1. Three migrations after `d9b3f5a7c2e4`: `formats.kind` with its classification; the three settings tables with their checks, triggers and eight initial defaults; the columns and checks of `applied_rates`. None refuses existing rows. Each downgrade drops what it added.
2. Development: `e2e/scripts/reset-data.sh`; the seeds set `Video` to `video` and record no campaign or line value and no measurement campaign, so every flight takes the defaults.
3. Deploy: verify `notMeasurableImpressions` with one real report before the release (after asking), then repeat the Equativ ingestion over each month with running Deal flights (`--from`/`--to`, since a `--date` run covers seven days; after asking before each month).
4. Rollback: downgrade the three migrations and redeploy the previous image; the values, their history and the frozen targets are lost, and no amount changes.
