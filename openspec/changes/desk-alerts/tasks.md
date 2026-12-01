> Reports go in `docs/reports/`, as in the previous changes. This differs from the rule in `openspec/config.yaml`, which asks for `specs/<change-name>/reports/` (design.md, decision 14).
>
> Every implementation task starts with its failing test, run red before the code; a task is done when that test and the suite it names pass. Resolving a value, the target check, the weighted target and the quality evaluation are domain functions tested without a database.
>
> Model: groups marked **(Opus)** are economic and are implemented with the latest Opus at high reasoning; every other group with Sonnet at medium effort (CLAUDE.md §10).
>
> Equativ: only the fake (`backend/tests/fixtures/fake_equativ.py`) is used until group 15. Each task of group 15 makes one real call and starts by asking the user for permission («pedir permiso»); without an explicit yes it is not done.

## 0. Setup: Feature Branch (MANDATORY - FIRST STEP)

- [ ] 0.1 Check that the work is on `feature/desk-alerts`, created from `feature/desk-costs` (`git branch --show-current` reports it and `git merge-base --is-ancestor feature/desk-costs HEAD` succeeds), and that `git status --short` is clean after the commit of this specification, before the first code change
- [ ] 0.2 Update `docs/product-description.md` (§5 with the target margin, the margin before the platform cost, the quality thresholds and the measurement campaigns; §6; §8 with the decisions of 2026-11-30) and the invariants of `openspec/config.yaml` (the target margin frozen at closing; the three settings tables only added), and check that they agree with the specs of this change; verify with a read-through

## 1. Access Matrix First

- [x] 1.1 Write the failing tests in `backend/tests/api/test_route_protection.py`: add the two `GET /targets` routes with `MARGIN_READERS` and the five `POST /targets` routes of `identity/access-matrix` with operations only to `ACCESS_MATRIX`, and a new `test_the_targets_routes_are_the_seven_of_desk_alerts`. Verify that `test_the_access_matrix_has_an_entry_for_every_route_and_no_entry_without_a_route` fails for the seven missing routes
- [x] 1.2 Add `backend/app/presentation/routers/targets.py` with the seven routes, their `require_roles` and a 501 body, and include it in the application; verify 1.1 and that every route answers 401 without a token and 403, with only `code` and `message`, to each role outside its entry (`finance` on the five `POST`, `business` and `trading` on all seven)

## 2. Masters: the Kind of a Format

- [x] 2.1 Write failing migration tests in a new `backend/tests/infrastructure/test_format_kind_migration.py`, on a scratch database as `test_campaign_costs_migration.py` does: the column `kind` is mandatory with the check (`display`, `video`); `Display` becomes `display`, `Vídeo` and `VIDEO` become `video`, `Banner` becomes `display`; `downgrade -1`; one head
- [x] 2.2 Add `kind` to `FormatRecord` and to the `Format` dataclass, generate the migration with `--autogenerate`, add the classification and the check by hand and review it; verify 2.1, a second `--autogenerate` with no difference and `test_migration_schema_sync.py`
- [x] 2.3 Write failing tests for the scenarios of `masters/commercial-masters` («A format carries its kind»): `load_masters` accepts `kind`, defaults it to `display` and refuses `audio` as `formats[n]` without its content, and rejects a file that names a stored format with another kind, naming the format and both kinds, while the same kind changes nothing (`backend/tests/scripts/`); the development seed and `backend/tests/fixtures/master_data.py` give `Video` the kind `video`; the example masters file loads; `GET /masters/formats` returns the kind
- [x] 2.4 Implement them in `load_masters.py` (the rejection among the references it checks), `seed_dev_data.py`, `master_data.py`, `deploy/masters.example.json` and the masters router; verify 2.3 and the masters suite

## 3. Settings Tables and Initial Defaults

- [x] 3.1 Write failing migration tests in a new `backend/tests/infrastructure/test_alert_settings_migration.py`: the three tables, their types, foreign keys and checks (a level without its key or with another level's key; a percentage below 0 or above 100; a null value on a `default` row; a `default` row with an author missing is accepted and a `campaign` row without an author is refused; `display` with `vtr`; a `line` threshold with a `format_kind`), the append-only trigger refusing an update and a delete on each, no floating-point column, the eight initial defaults with the values of `campaign/alert-settings` and no author, `downgrade -1`, one head
- [x] 3.2 Add the three models, generate the migration with `--autogenerate`, add the checks, triggers and the eight inserts by hand and review it; verify 3.1, a second `--autogenerate` with no difference and `test_migration_schema_sync.py`

## 4. Domain: Families, Kinds and the Resolution of a Value

- [x] 4.1 Write failing tests in a new `backend/tests/domain/test_alert_settings.py`: `channel_family` maps `Directo` and `Deal` to `display`, `DOOH` to `dooh`, `CTV` to `ctv` and `DEMO Channel` to none, and a test pins the four names of the catalogue; the threshold kind of a `CTV` line is `video` whatever its format; `resolve_setting` with every scenario of «Every flight has a target margin resolved line first» and «Every threshold is resolved line first» (line, campaign, default, «Volver al valor heredado» at each level, nothing at any level); `row_in_force` takes the row with the highest id whatever the order, and none from no rows; `AlertSettings.default_target_margin` gives the family's default and none for `DEMO Channel`, and a campaign or line value still gives that channel a target
- [x] 4.2 Implement `ChannelFamily`, `FormatKind`, `QualityMetric`, `SettingSource`, `SettingValue`, `ResolvedSetting`, `AlertSettings`, `channel_family`, `threshold_kind` and `resolve_setting` in `backend/app/domain/value_objects/alert_settings.py` and `backend/app/domain/services/alert_settings.py` (which also holds `row_in_force`), add the services module to `MARGIN_MODULES` and the value-object module, which names the channels, to `FLOAT_FREE_MODULES` only, in `test_margin_model_integrity.py`; verify 4.1 and that file
- [x] 4.3 Write a test in a new `backend/tests/infrastructure/test_channel_family_coverage.py` that fails when a channel whose name does not start with `DEMO` has no family: it loads, each into an empty test database that the test rolls back (`rolled_back_session`, as the seed and loader tests do), the development seed with the margin demo, `backend/tests/fixtures/master_data.py`, and `deploy/masters.example.json` through `load_masters`, reads every channel and asserts that `channel_family` gives a family to each one except the `DEMO` channels, naming the channel that has none. Show it red by adding a channel `Programática` to a copy of the example masters file in the test's own scratch data, then green on the real files; verify it in the backend suite

## 5. Domain: the Target Check of a Flight (Opus)

- [x] 5.1 Write failing tests in a new `backend/tests/domain/test_target_margin.py` with every scenario of «A flight's total margin is checked against its target»: 38.00 % against 40.00 is `below_target` and provisional while running; 40.00 % is `on_target`; 39.996 % shows "40.00" and is `on_target`; the platform cost takes 41.00 % to 38.00 %; 4,999 delivered is `insufficient_volume` and 5,000 is evaluated; a DOOH flight counts 6,000.0000 OTS, not its 1,200 impressions; zero revenue is `no_revenue` and still `below_cost`; a `Deal` flight with a negative revenue and a negative margin, which would read `on_target`, is `no_revenue` and still `below_cost`; a measurement campaign is `measurement_campaign`; no target is `no_target`; the order of the rules (a measurement campaign without revenue is `measurement_campaign`)
- [x] 5.2 Implement `TargetCheck` (status, target with its source, provisional; no default) and `check_target` in `backend/app/domain/services/target_margin.py`, raising `ValueError` for a flight that has not started; verify 5.1 and the domain suite
- [x] 5.3 Write failing tests in `backend/tests/domain/test_priced_flights.py`: `price_flights` with an `AlertSettings` gives each started flight its resolved target and source and its campaign's measurement flag; a campaign value reaches every line without a line value; the order of the input does not change them
- [x] 5.4 Add the `alert_settings` argument to `price_flights` and `target` and `measurement_campaign` to `PricedFlight` (and to the test builders, defaulting to the initial defaults and false); update the two callers to pass `AlertSettings` from a new `AlertSettingsRepository.current()` stub marked `TODO(desk-alerts 7.4)` that returns empty mappings; the argument is required and inserted into every existing call by a throwaway script, whose diff adds the argument and nothing else; verify 5.3 and the domain suite

## 6. Domain: the Weighted Target and the Margin Before the Platform Cost (Opus)

- [ ] 6.1 Write failing tests in `backend/tests/domain/test_margin_totals.py` with every scenario of «A line, a campaign and the totals are checked against the target of their flights weighted by revenue»: 6,000.00 € at 40.00 and 4,000.00 € at 25.00 give "34.00" and `on_target` with one flight below; a margin of 800.00 € gives "33.00" and `below_target`; a flight not evaluated weighs nothing ("40.00" against "42.00"); nothing evaluated is `not_evaluated` with null percentages; a measurement campaign adds nothing to the totals' target but its revenue and margin still add; a level with one evaluated flight agrees with it (a property test over random flights); and `margin_before_platform_cost` and its percentage at every level («Every level carries the margin before the platform cost»)
- [ ] 6.2 Add the exact sums, the two percentages, the check and the two counts to `MarginTotals`, `total_flights` and `total_lines`, and `margin_before_platform_cost` to the flight's report; verify 6.1, the domain suite, and a random comparison against `HEAD`: tens of thousands of random lines and campaigns give the same `MarginTotals`, field by field, the new fields aside

## 7. Closing: the Target Frozen (Opus)

- [ ] 7.1 Write failing migration tests in a new `backend/tests/infrastructure/test_target_snapshot_migration.py`: the columns of `applied_rates`, their values on existing rows (no target, no source, measurement false), the check pairing the target with its source, the check on the source, `downgrade -1`
- [ ] 7.2 Add the columns and the migration, review it; verify 7.1 and `test_migration_schema_sync.py`
- [ ] 7.3 Write failing service tests in `backend/tests/infrastructure/test_margin_closing_service.py` with the scenarios of `finance/rebate-accrual` («Closing a month freezes the target margin of every flight it covers»): the row holds 35.00 and `campaign`; a later campaign value leaves it at 35.00; the measurement flag frozen keeps `measurement_campaign` after the campaign is unmarked; a `DEMO Channel` flight is frozen with no target; the pending-close read of every target, source and check equals the read after the closing
- [ ] 7.4 Write them in `AppliedRateRepository.save`, read them back into `FrozenRates`, and implement `SqlAlchemyAlertSettingsRepository.current()` (rows in force by highest id); verify 7.3 and every closing test
- [ ] 7.5 Random comparison against `HEAD`, with a mutation: tens of thousands of random flights priced and closed give the same `PricedFlight`, snapshot and `applied_rates` figures as `HEAD`, field by field, the new fields aside; then apply a deliberate mutation in the working tree (the platform cost rounded half even), check that the comparison fails, revert it and check that it passes again; record the three runs in the report of task 17, and verify that `git grep -n "TODO(desk-alerts" -- backend` prints nothing: no provisional marker of groups 5 to 7 is left

## 8. Writing and Reading the Settings

- [ ] 8.1 Write failing tests in a new `backend/tests/api/test_alert_settings_endpoint.py` with every scenario of «Operations records the defaults»: 201 with the author's name; the video CTR changes alone; each 422; 403 as `finance`, `business` and `trading`; 401 without a token; nothing written on a refusal; the database refuses an update or a delete
- [ ] 8.2 Implement `AlertSettingsService.record_default_target_margin` and `record_default_threshold`, their repository and the two routes; verify 8.1
- [ ] 8.3 Write failing tests in the same file with every scenario of «Operations records the values of a campaign and of its lines» and «Every value is only added and the latest is in force»: campaign and line target margins and thresholds; «Volver al valor heredado»; the measurement flag on and off; 404 `campaign_not_found` and `campaign_line_not_found`; 422 `metric_not_evaluated` for CTR on a `CTV` line and any threshold on a `DOOH` line; each 422 `validation_error`; no review event and no month lock (spied, as in `test_campaign_costs_endpoint.py`); 403 as `finance`, `business` and `trading`
- [ ] 8.4 Implement `record_target_margin`, `record_threshold` and `record_measurement` and the three routes; verify 8.3
- [ ] 8.5 Write failing tests for the two reads with the scenarios of «The values are read with their history»: in force, history latest first with names and a migration default without author; a line's resolved value and source; a campaign with no values; 404; 403 as `business` and `trading`; nothing written
- [ ] 8.6 Implement `defaults()` and `campaign(campaign_id)` and the two routes; verify 8.5 and the API suite

## 9. Reading the Margin

- [ ] 9.1 Write failing tests in `backend/tests/api/test_margin_endpoint.py` and `test_response_schema_descriptions.py` with the scenarios of `finance/margin-reporting` («Every level carries the target margin and its check», «Every level carries the margin before the platform cost») and of «The target margin is restricted to operations and finance»: every new field at every level; a closed flight reads its frozen target; a measurement campaign; a flight closed before this change is `no_target`; the delivery status walked for `business` and `trading` carries none of the target fields
- [ ] 9.2 Add the fields to `backend/app/presentation/schemas/margin.py` and `MarginQueryService` (the check from the priced flight while unfrozen, from `FrozenRates` once closed); verify 9.1 and the whole backend suite
- [ ] 9.3 Random comparison against `HEAD`, with a mutation: tens of thousands of random periods read through `GET /margin` give the same body as `HEAD`, field by field, the new fields removed; then apply a deliberate mutation in the working tree (`margin_pct` rounded half even), check that the comparison fails, revert it and check that it passes again; record the three runs in the report of task 17

## 10. Equativ Measurable Impressions (fake only)

- [ ] 10.1 Write failing tests in `backend/tests/infrastructure/test_equativ_delivery_client.py` with the scenarios of `delivery/delivery-ingestion`: the report asks for `notMeasurableImpressions`; 61,628 impressions with 1,628 not measurable give 60,000 measurable; more not-measurable than impressions, or a missing column, fail as a format error; and in the ingestion tests, a day outside the window keeps zero and a `--date` run stores it
- [ ] 10.2 Add the metric to `equativ_delivery_client.py` and to `fake_equativ.py` (defaulting to zero); verify 10.1 and the ingestion suite, with no real call

## 11. Domain: Quality Evaluation

- [ ] 11.1 Write failing tests in a new `backend/tests/domain/test_quality.py` with every scenario of `campaign/quality-alerts`: the applicability table row by row; CTR 0.35 below 0.40; 479 clicks give "0.39" below and 480 give "0.40" met; viewability 64,999 / 100,000 gives "64.99" below and 65,000 "65.00" met; VTR "74.00" below 75.00; 4,999 impressions `insufficient_volume` with a null value; viewability on 4,000 measurable `insufficient_volume` while CTR is evaluated; an inconsistent day gives `no_measurement_data`; a measurement campaign has no check; a metric without a threshold is not checked; `value_pct` shown below its threshold exactly when flagged (a property test over random counts)
- [ ] 11.2 Implement `QualityInputs`, `QualityCheck`, `QualityStatus` and `evaluate_quality` in `backend/app/domain/services/quality.py`; verify 11.1 and the domain suite

## 12. Daily Status: the Quality Checks

- [ ] 12.1 Write failing repository tests in `backend/tests/infrastructure/test_sqlalchemy_campaign_status_repository.py`: the four sums and the count of inconsistent days over the flight's start to D-1 only, the channel name, the format kind, the line and the campaign, zero without delivery; and a check that no delivery row is fetched
- [ ] 12.2 Add them to `list_running_flights` and `FlightDeliveryFigures`; verify 12.1
- [ ] 12.3 Write failing tests in `backend/tests/application/test_campaign_status_service.py`, `backend/tests/api/test_campaign_status_endpoint.py` and `test_response_schema_descriptions.py` with the scenarios of the modified requirement of `campaign/daily-status`: `quality_checks`, `quality_flag` and `measurement_campaign`; a row with only a quality warning comes first; a DOOH row and a measurement campaign carry no checks; a campaign threshold shows the source `campaign`; a `trading` user receives the checks and no money or target field
- [ ] 12.4 Resolve the thresholds in `CampaignStatusService` with `AlertSettings`, call `evaluate_quality`, add the flag to the order and the fields to `CampaignStatusRow` and `CampaignStatusResponse`; verify 12.3 and the status suite

## 13. Acceptance

- [ ] 13.1 Run the acceptance tests against the sheets and the two database acceptance tests with the private sheets present; verify that every expected value is unchanged, since the target adds no amount, and record it in the report of task 17
- [ ] 13.2 Add to `backend/tests/api/test_acceptance_closed_month_database.py` one test that sets a campaign target margin on the closed month before closing it, and checks that every figure still matches the sheet, that its flights carry the frozen target with the source `campaign`, and that a later value leaves them as they were

## 14. Screens

- [ ] 14.1 Write failing Vitest tests in `frontend/tests/unit/features/status/` with the scenarios of «The status screen shows the quality checks» and «A measurement campaign is labelled everywhere it is listed»: «CTR 0,35 % < 0,40 % · campaña» as a warning, «VTR: volumen insuficiente (3.200 de 5.000)», «Visibilidad: sin datos de medición», «Medición», the server's order kept
- [ ] 14.2 Implement them in `StatusTable.tsx`, `messages.ts` and `frontend/lib/api/status.ts`; verify 14.1 and the frontend suite
- [ ] 14.3 Write failing Vitest tests in `frontend/tests/unit/features/margin/` with the scenarios of «The margin screen shows the target margin and its warning»: «Objetivo 40 % · Por defecto» and «Bajo objetivo» marked provisional; the weighted target, the evaluated margin and the count at each level; «Margen sin coste de plataforma» 4.100,00 € and 41 %; «Sin objetivo», «Sin ingreso», «Volumen insuficiente»; «Medición» without «Bajo objetivo»; `no-arithmetic.test.ts` still passes
- [ ] 14.4 Implement them in `Figures.tsx`, `Flags.tsx`, `messages.ts` and `frontend/lib/api/margin.ts`; verify 14.3 and the frontend suite
- [ ] 14.5 Write failing Vitest tests in `frontend/tests/unit/features/targets/` with the scenarios of «The defaults screen shows and records the defaults» and «The campaign dialog shows and records the values of a campaign and its lines»: the eight defaults with history, forms for `operations` only, the navigation link for `operations` and `finance` only, the dialog's resolved values and sources, «Volver al valor heredado», the measurement flag, the campaign selector of «Objetivos y umbrales» listing a campaign that has not started and opening its dialog, the Spanish messages of `metric_not_evaluated` and `campaign_line_not_found`, the dialog staying open while the margin is read again
- [ ] 14.6 Implement `frontend/app/(authenticated)/targets/page.tsx`, `frontend/features/targets/` (the page, its campaign selector over `GET /campaigns` and `CampaignTargetsDialog.tsx`), the button beside «Costes de la campaña», the link in `frontend/lib/auth/navigation.ts` and `frontend/lib/api/targets.ts`; verify 14.5, the frontend suite and the typecheck

## 15. Equativ: Real Calls (each asks the user for permission first)

- [ ] 15.1 Ask the user for permission («pedir permiso») to request one real Equativ report with `notMeasurableImpressions` for one past day; only after an explicit yes, run it from the development environment, check that it succeeds and that every row has not-measurable impressions between 0 and its impressions, and record in `docs/reports/YYYY-MM-DD-step-15-equativ.md` the outcome and the counts only, with no identifier, name, amount or token
- [ ] 15.2 Ask the user for permission («pedir permiso») to repeat the Equativ ingestion with `--date` over the months that hold running Deal flights in the development environment; only after an explicit yes, run it, check that no running Deal flight still shows «Sin datos de medición», and record the windows and the outcome in the same report; write the same procedure, for production, in `docs/deploy.md` (task 20.3)

## 16. Review and Update Existing Unit Tests (MANDATORY)

- [ ] 16.1 Review the tests whose meaning changed and record each in `docs/reports/YYYY-MM-DD-step-16-test-review.md`: the Equativ client tests that pinned zero measurable impressions; the status tests that pinned the order and the fields of a row; the `/targets` and `/margin` routes of `test_route_protection.py`; the schema descriptions; `test_margin_totals.py`; every builder that now takes the new fields of `PricedFlight`, `FrozenRates`, `MarginTotals` and `FlightDeliveryFigures`

## 17. Run Unit Tests and Verify Database State (MANDATORY)

- [ ] 17.1 Capture the pre-test baseline of the development database: row counts of `formats`, `target_margin_settings`, `quality_threshold_settings`, `campaign_measurement_settings`, `applied_rates`, `closed_flight_snapshots`, `month_closings`, `campaign_period_reviews`, `daily_deliveries` and `ingestion_batches`
- [ ] 17.2 Run the targeted tests of tasks 1 to 14, then the whole backend suite (`pytest`), the acceptance tests, mypy on the touched files as `docs/base-standards.md` §4 says, and the frontend suite (`npm test`), recording totals, failures and runtime; compare test by test with `HEAD`, not totals
- [ ] 17.3 Re-check the baseline and restore any change the tests left
- [ ] 17.4 Create `docs/reports/YYYY-MM-DD-step-17-unit-test-and-db-verification.md` with the runs of 7.5, 9.3 and 13.1; the step is complete only once it exists

## 18. Manual Endpoint Testing with curl (MANDATORY - AGENT MUST EXECUTE)

- [ ] 18.1 With the stack reset by `e2e/scripts/reset-data.sh` and test-issuer tokens: `GET /api/targets/defaults` as `finance` with the eight defaults; `POST /api/targets/defaults/quality-thresholds` (video CTR) as `operations`, then the 422 of `display` with `vtr`; 403 as `finance`, `business` and `trading`
- [ ] 18.2 `GET /api/targets/campaigns/{id}` and a line threshold for a campaign that has not started; `POST /api/targets/campaigns/{id}/target-margins` for the campaign and for one line, a line threshold, a 422 `metric_not_evaluated` and «Volver al valor heredado» as `operations`; `GET /api/targets/campaigns/{id}` as `finance` with the resolved values and sources; `GET /api/margin` with the target, the check, the weighted target and the margin before the platform cost; `GET /api/campaign-status` as `trading` with the quality checks and no target field
- [ ] 18.3 Mark a campaign as a measurement campaign and check both reads; review and close a month and check the frozen target in `GET /api/margin` after changing the campaign's value; check that recording a value wrote no review event
- [ ] 18.4 Restore the development database with `e2e/scripts/reset-data.sh` (a closing cannot be undone), check the baseline of 17.1, and document every command and response in `docs/reports/YYYY-MM-DD-step-18-curl.md` with no identifier, name, amount or token of a real DSP

## 19. E2E Testing with Playwright (MANDATORY - AGENT MUST EXECUTE)

- [ ] 19.1 Add a new `e2e/tests/targets.spec.ts`: as `operations`, change a default on «Objetivos y umbrales», register a campaign whose flights start next month, open «Objetivos y avisos de la campaña» from the selector of «Objetivos y umbrales» and set a line threshold before its launch, then open the dialog of a running campaign from «Margen», set a campaign and a line target and a line threshold, check «Objetivo» and «Bajo objetivo» on «Margen» and a quality chip on «Estado diario», mark the campaign as a measurement campaign and check «Medición» and the warnings gone, close the month and read the frozen target; as `finance`, the screen and the dialog without forms
- [ ] 19.2 Extend `e2e/tests/roles-matrix.spec.ts` and `navigation-roles.spec.ts`: `business` and `trading` get 403 on the seven routes, have no link to «Objetivos y umbrales» and see no «Objetivo», «Bajo objetivo» or «Margen sin coste de plataforma»; `trading` sees the quality chips; check `e2e/` for any visible text this change replaces (`git grep` of the old texts)
- [ ] 19.3 Reset the E2E data with `e2e/scripts/reset-data.sh`, run the whole Playwright suite, check both screens and the dialog in the browser as `operations`, `finance` and `trading`, restore the data, and document the run in `docs/reports/YYYY-MM-DD-step-19-e2e.md`

## 20. Update Technical Documentation (MANDATORY)

- [ ] 20.1 Check that the invariants of `openspec/config.yaml` agree with the implementation: the target margin, its source and the measurement flag frozen at closing; the three settings tables only added; the thresholds not frozen
- [ ] 20.2 Update `readme.md`: the target margin and its check, the weighted target, the margin before the platform cost, the quality checks and their table, the measurement campaigns, the data model of the three tables, `formats.kind` and the new columns of `applied_rates`, the seven routes with their roles, the new screen and dialog
- [ ] 20.3 Update `docs/deploy.md`: what the release's three migrations do to an existing database (formats classified, eight defaults, closed months without a target), the real check of `notMeasurableImpressions` before deploying and the repeated Equativ ingestion with `--date` after it (task 15.2), each only with the user's permission; and check that `docs/product-description.md` still agrees with the specs after the implementation
