> Reports go in `docs/reports/`, as in the previous changes. This differs from the rule in `openspec/config.yaml`, which asks for `specs/<change-name>/reports/` (design.md, decision 10).
>
> Every implementation task starts with its failing test, run red before the code; a task is done when that test and the suite it names pass. The split of the fixed cost, the extra cost, the six-term margin and the exception's rebate and counter are domain functions tested without a database.

## 0. Setup: Create Feature Branch (MANDATORY - FIRST STEP)

- [x] 0.1 Rename the branch of this specification to `feature/desk-costs` with `git branch -m feature/desk-costs` before its commit; verify that `git branch --show-current` reports it and `git status --short` is clean after that commit, before the first code change. `desk-alerts` will start from `feature/desk-costs` once this change is complete
- [x] 0.2 Check that `docs/product-description.md` and `openspec/config.yaml`, revised with this specification (§4, §5, §5.9, §5.12, §6 and §8; the margin and snapshot invariants), agree with the specs of this change; verify with a read-through

## 1. Access Matrix First

- [x] 1.1 Write the failing tests in `backend/tests/api/test_route_protection.py`: add `("/margin/campaigns/{campaign_id}/costs", "GET")` with `MARGIN_READERS` and the three `POST` routes of `identity/access-matrix` with operations only to `ACCESS_MATRIX`; turn `test_the_margin_routes_are_the_four_of_this_change` into the eight `/margin` routes. Verify that `test_the_access_matrix_has_an_entry_for_every_route_and_no_entry_without_a_route` fails for the four missing routes
- [x] 1.2 Add the four routes to `backend/app/presentation/routers/margin.py` with their `require_roles` and a 501 body; verify 1.1 and that every route answers 401 without a token and 403, with only `code` and `message`, to each role outside its entry (`finance` on the three `POST`, `business` and `trading` on all four)

## 2. Domain: the Split of the Fixed Cost

- [x] 2.1 Write failing tests in a new `backend/tests/domain/test_fixed_cost.py` for `split_fixed_cost` with the scenarios of `finance/campaign-costs` («The fixed cost is split between the started flights of its month»): 1,000.00 € on 5,000.00 / 3,000.00 / 2,000.00 € gives 500.00 / 300.00 / 200.00; 100.01 € gives 50.01 / 30.00 / 20.00; three equal weights with ids 7 and 4 on the same day give the cent to id 4; all weights zero split 90.00 € in 30.00 each; a zero weight beside a positive one takes 0.00; the parts always add up to the amount (a property test over random amounts and weights); a negative amount or no share is refused
- [x] 2.2 Implement `FixedCostShare` and `split_fixed_cost` in `backend/app/domain/services/fixed_cost.py`, in whole cents, and add the module to `MARGIN_MODULES` in `test_margin_model_integrity.py`; verify 2.1 and that file

## 3. Domain: the Extra Cost and the Six-Term Margin

- [x] 3.1 Write failing tests in `backend/tests/domain/test_flight_margin.py` and `test_margin_totals.py` with the scenarios of `finance/margin-calculation` and `finance/campaign-costs`: 700,000 impressions at 0.50 € per thousand give 350.00 €; a DOOH flight pays 6.00 € on 12,000 impressions, not on its OTS; 12,345 impressions give 6.17 €; a running flight pays 45.00 € on 90,000 impressions; the worked flight with a fixed cost of 500.00 € has a margin of −125.00 €, "-3.57" and `below_cost`; a zero-sale flight's margin is minus its four costs; lines, campaigns and totals add `extra_cost` and `fixed_cost`
- [x] 3.2 Write failing tests in `backend/tests/domain/test_priced_flights.py`: `price_flights` splits a campaign period's fixed cost between its started flights by contracted revenue (625.00 / 375.00 with `as_of` 2026-10-10, 500.00 / 300.00 / 200.00 with 2026-10-20); a campaign period with no started flight gives no part; a flight not frozen in a month that holds a closing header (registered after the closing) takes 0.00, while the campaign's flights of a month without a header still share their own month's fixed cost whole; flights without a price share it in equal parts; the order of the input does not change the split; the extra rate in force reaches every flight of the campaign
- [x] 3.3 Add the fields of design decision 2 to `FlightFacts`, `FlightEconomics`, `FlightMargin` and `MarginTotals` (and to the builder of `backend/tests/fixtures/flight_inputs.py`, defaulting to zero and none), the extra cost and the six terms to `calculate_flight_margin`, the sums to `total_flights` and `total_lines`, and the split to `price_flights`; verify 3.1, 3.2, the domain suite, and a random comparison against `HEAD`: tens of thousands of random flights without costs give the same `FlightMargin`, field by field, the new fields at zero

## 4. Domain: the Rebate Exception

- [x] 4.1 Write failing tests in `backend/tests/domain/test_rebate_engine.py`, `test_rebate_counters.py` and `test_rebate_ladder.py` with every scenario of `finance/rebate-exception` and of the modified requirements of `finance/rebate-accrual` and `finance/rebate-schedule`: 8,000.00 € at 0.05 gives 400.00 € at step 0 with no schedule, source year or zero reason; `none` gives 0.00 €; the gross of a target flight at 0.08 gives 440.00 €; a running flight billed 450.00 € gives 22.50 € and moves no counter; on a counter at 95,000 € with 10 % / 15 % at 100,000 €, counting leaves 103,000 € and the next flight of 2,000 € pays 300 €, not counting leaves 95,000 € and the next pays 200 €; an agency matching at step 1 keeps the agency's counter; the order of the input does not matter
- [x] 4.2 Implement `RebateExceptionMode`, `RebateException`, `LadderStep.CAMPAIGN_EXCEPTION`, the field `exception` of `RebateFlight` and `FlightRebate`, and the exception in `calculate_rebates` (design decision 3); pass `facts.rebate_exception` from `price_flights`; verify 4.1, the domain suite, and a random comparison against `HEAD` of `calculate_rebates` without exceptions

## 5. Domain: the Snapshot and the Check of a Closed Flight

- [x] 5.1 Write failing tests in `backend/tests/domain/test_closed_flight.py`: `snapshot_of` copies the extra cost, the fixed cost and its row; `margin_from_snapshot` returns both, and zero for a snapshot without them; `check_closed_delivery` with a frozen extra rate of 0.50 € and a fixed cost of 500.00 € on the restated flight gives a current margin of −1,175.00 €, a difference of −1,050.00 € and an `extra_cost_difference` of 250.00 €; with the frozen delivery it raises nothing
- [x] 5.2 Implement them in `ClosedFlightSnapshot`, `FrozenRates`, `ClosedDeliveryCheck` and `closed_flight.py`; verify 5.1, the domain suite, and that `git grep` finds no provisional marker of group 5 left in `backend`

## 6. Tables of the Three Costs and the Facts Query

- [x] 6.1 Write failing migration tests in a new `backend/tests/infrastructure/test_campaign_costs_migration.py`, on a scratch database as `test_billing_adjustments_migration.py` does: the three tables, their types, their foreign keys and checks (a negative amount or rate, a blank concept or reason, a rate above 1, `fixed_rate` without a rate, a rate with another mode, `schedule` with a flag, `none` without one), the append-only trigger refusing an update and a delete on each, no floating-point column, `downgrade -1`, one head
- [x] 6.2 Add the three models, generate the migration with `--autogenerate`, add the checks and triggers by hand and review it; verify 6.1, a second `--autogenerate` with no difference and `test_migration_schema_sync.py`
- [x] 6.3 Write failing repository tests in `backend/tests/infrastructure/test_margin_repositories.py`: `open_ended_flights` and `list_flights` carry the campaign period, whether the month holds a closing header, the fixed cost in force of the campaign period (highest id), the extra rate in force of the campaign and its exception in force, none when the latest is `schedule`, and zero or none without rows
- [x] 6.4 Add them to `_flight_facts_query` with lateral subqueries; verify 6.3, the repository suite, and that `git grep` finds no provisional marker of group 6 left in `backend`

## 7. Closing: the Costs and the Exception Frozen

- [x] 7.1 Write failing migration tests in a new `backend/tests/infrastructure/test_costs_snapshot_migration.py`: the columns of `applied_rates` and `closed_flight_snapshots`, their defaults on existing rows (zero costs, zero extra rate, no exception), the ladder check accepting 0, the check pairing step 0 with an exception, `downgrade -1`
- [x] 7.2 Add the columns and the migration, review it; verify 7.1 and `test_migration_schema_sync.py`
- [x] 7.3 Write failing service tests in `backend/tests/infrastructure/test_margin_closing_service.py` with the scenarios of `finance/rebate-accrual` («Closing a month freezes the costs and the rebate exception of every flight it covers»): the snapshot holds 350.00 € and 500.00 € and the fixed cost row, `applied_rates` the extra rate 0.50 and, for an exempted flight, step 0, the exception and equal positions when it does not count; the pending-close read equals the closing to the cent; a flight closed by a second closing of the month carries a fixed cost of 0.00 € and the first ones keep theirs
- [x] 7.4 Write them in `AppliedRateRepository.save` and the snapshot record, and read them back into `FrozenRates`; verify 7.3, every closing test, and that `git grep` finds no provisional marker of group 7 left in `backend`

## 8. Review: the Three New Causes

- [x] 8.1 Write failing tests in `backend/tests/domain/test_review_state.py` for `ReviewCause.names_a_flight`, and failing migration tests for `campaign_period_reviews`: the three causes accepted only without a flight, the old ones unchanged, a downgrade refused while an event holds a new cause
- [x] 8.2 Add the causes, the property and the migration, and the function that reopens a campaign period without a flight in `sqlalchemy_review_repository.py`; verify 8.1 and the review suite

## 9. Writing the Costs

- [x] 9.1 Write failing tests in a new `backend/tests/api/test_campaign_costs_endpoint.py` with every scenario of `finance/campaign-costs` («A campaign month can carry a fixed cost» and «A campaign can carry an extra cost per thousand delivered impressions»): 201 with the author's name; the latest in force; zero removes; 404 `campaign_not_found` and `campaign_month_not_found`; 409 `month_closed`; each 422; 403 as `finance`, `business` and `trading`; 401 without a token; nothing written on a refusal; the database refuses an update or a delete
- [x] 9.2 Implement `CampaignCostService.record_fixed_cost` and `record_extra_cost`, their transaction and the two routes (design decision 6: the locks, ascending and re-read); verify 9.1
- [x] 9.3 Write failing tests in the same file with every scenario of `finance/rebate-exception` («A campaign can carry a rebate exception»): the three modes, each 422, 404, 403 as `finance`, `business` and `trading`, 401
- [x] 9.4 Implement `record_rebate_exception` and its route; verify 9.3
- [x] 9.5 Write failing tests in `backend/tests/api/test_campaign_costs_endpoint.py`, beside the writes they reopen for, with the scenarios of `finance/monthly-review` («An edit of the billing returns the campaign to pending review»): a fixed cost reopens its month naming its cause and no flight; an extra cost and an exception reopen October and November and leave September closed; an exception does not reopen another campaign of the group; a campaign pending review gets no event; a refused edit writes no event; the locks are taken before the write (spied, as in `test_billing_adjustments_endpoint.py`); a reopening that fails leaves the cost unwritten
- [x] 9.6 Call the reopening from the three writes in their transactions; verify 9.5, 9.1 and 9.3
- [x] 9.7 Write failing tests for `GET /margin/campaigns/{campaign_id}/costs` with the scenarios of «The costs of a campaign are read with their history»: in force and history, latest first, with names; a campaign without costs; 404; 403 as `business` and `trading`; nothing written
- [x] 9.8 Implement `CampaignCostService.costs` and the route; verify 9.7

## 10. Reading the Margin

- [x] 10.1 Write failing tests in `backend/tests/api/test_margin_endpoint.py`, `test_margin_delivery_change_endpoint.py` and `test_response_schema_descriptions.py` with the scenarios of `finance/margin-reporting` («Every level carries the extra cost and the fixed cost»): `extra_cost`, `fixed_cost` and their sums at every level; `rates.extra_rate` and `rates.rebate_exception`; `rebate_step` 0; `extra_cost_difference`; zeros and null without costs; a filtered month carries only its fixed cost; the delivery status walked for `business` and `trading` carries none of the new fields
- [x] 10.2 Add the fields to `backend/app/presentation/schemas/margin.py` and `MarginQueryService`; verify 10.1 and the whole backend suite
- [x] 10.3 Write a failing test in `backend/tests/api/test_margin_endpoint.py` for «The effective rebate rate has six decimals in every state» (a running flight read 22 decimals and a closed one 12), then serialize `effective_rebate_rate` as a `RateString`; verify the API suite, Vitest, the typecheck and mypy, and update the example of `readme.md`

## 11. Acceptance

- [x] 11.1 Run the acceptance tests against the sheets and the two database acceptance tests with the private sheets present; verify that every expected value is unchanged, since the sheets carry no fixed cost, extra cost or exception, and record it in the report of task 14
- [x] 11.2 Add to `backend/tests/api/test_acceptance_closed_month_database.py` one test that records, on the closed month, a fixed cost and an extra cost for one campaign before reviewing and closing, and checks that only that campaign's margin moves, by exactly the two costs, and that the rows of every other campaign still match the sheet; verify it

## 12. Screens

- [x] 12.1 Write failing Vitest tests in `frontend/tests/unit/features/margin/` with the scenarios of «The margin screen shows and records the costs of a campaign»: «Coste extra» and «Coste fijo» at every level; «Sin extraprima» or «Tasa fija» with its rate, and «, no suma al contador» when it does not count, beside an exempted rebate («Tasa fija 5 %, no suma al contador»); «Costes de la campaña» with the costs, the exception and their histories by name; the forms for `operations` only, with the concept or reason required; the help text of the extra cost; the Spanish message of `month_closed`; `no-arithmetic.test.ts` still passes
- [x] 12.2 Implement `frontend/features/margin/CostsDialog.tsx`, the labels in `Figures.tsx` and `messages.ts`, and the types and calls in `frontend/lib/api/margin.ts`; verify 12.1 and the frontend suite
- [x] 12.3 Write a failing test in `frontend/tests/unit/app/margin/margin-costs.test.tsx`: after a cost is recorded, the dialog stays open with the cost in force and the campaign card stays open while the margin is read again; then keep the margin tree on screen during that reading instead of the loading notice

## 13. Review and Update Existing Unit Tests (MANDATORY)

- [x] 13.1 Review the tests whose meaning changed and record each in `docs/reports/YYYY-MM-DD-step-13-test-review.md`: the margin formula of `test_flight_margin.py`, `test_closed_flight.py`, `test_margin_coherence.py` and `test_margin_end_to_end.py`; the ladder steps of `test_rebate_ladder.py` and of the migration tests that pin `(1, 2, 3, 4, 5, 6, 8)`; the review causes of `test_review_state.py`; the `/margin` routes of `test_route_protection.py`; the schema descriptions; and every builder that now takes the new fields

## 14. Run Unit Tests and Verify Database State (MANDATORY)

- [x] 14.1 Capture the pre-test baseline of the development database: row counts of `applied_rates`, `closed_flight_snapshots`, `month_closings`, `campaign_period_reviews`, `campaign_fixed_costs`, `campaign_extra_costs`, `campaign_rebate_exceptions`, `daily_deliveries` and `ingestion_batches`
- [x] 14.2 Run the targeted tests of tasks 1 to 12, then the whole backend suite (`pytest`), the acceptance tests, mypy on the touched files as `docs/base-standards.md` §4 says, and the frontend suite (`npm test`), recording totals, failures and runtime; compare test by test with `HEAD`, not totals
- [x] 14.3 Re-check the baseline and restore any change the tests left
- [x] 14.4 Create `docs/reports/YYYY-MM-DD-step-14-unit-test-and-db-verification.md`; the step is complete only once it exists

## 15. Manual Endpoint Testing with curl (MANDATORY - AGENT MUST EXECUTE)

- [x] 15.1 With the stack reset by `e2e/scripts/reset-data.sh` and test-issuer tokens: `POST /api/margin/campaigns/{id}/fixed-costs` for the demo's pending month as `operations`, then `GET /api/margin` with the split between its flights and the campaign's whole fixed cost; the 404 of a month without flights and the 422 without concept; 403 as `finance`, `business` and `trading`
- [x] 15.2 `POST /api/margin/campaigns/{id}/extra-costs` and `/rebate-exceptions` (`fixed_rate` that does not count, then `schedule`) as `operations`; `GET /api/margin` with the extra cost, step 0 and the exception, then the ladder again; `GET /api/margin/campaigns/{id}/costs` as `finance` with the histories and names, and 403 as `business` and `trading`; `GET /api/campaign-status` as `trading` with none of the new fields
- [x] 15.3 Review the campaign through `POST /api/billing/reviews`, record an extra cost and check it is pending review again; review it and close the month; check the frozen costs in `GET /api/margin`, 409 `month_closed` on a fixed cost of that month, and a new extra rate that leaves the closed month as it was
- [x] 15.4 Restore the development database with `e2e/scripts/reset-data.sh` (a closing cannot be undone), check the baseline of 14.1, and document every command and response in `docs/reports/YYYY-MM-DD-step-15-curl.md` with no identifier, name, amount or token of a real DSP

## 16. E2E Testing with Playwright (MANDATORY - AGENT MUST EXECUTE)

- [x] 16.1 Add to `e2e/tests/margin.spec.ts` a flow as `operations`: open «Costes de la campaña» of a campaign it registers, record a fixed cost, an extra cost and a fixed rate that does not count, check «Coste fijo», «Coste extra» and «Tasa fija» on the screen and «Pendiente de revisión» on the billing screen, review, close and read the frozen figures; and as `finance`, the dialog without forms
- [x] 16.2 Extend `e2e/tests/roles-matrix.spec.ts`: `business` and `trading` get 403 on the four routes and see no «Coste fijo», «Coste extra» or exception anywhere; check `e2e/` for any visible text this change replaces
- [x] 16.3 Reset the E2E data with `e2e/scripts/reset-data.sh`, run the whole Playwright suite, check the dialog in the browser as `operations` and `finance`, restore the data, and document the run in `docs/reports/YYYY-MM-DD-step-16-e2e.md`

## 17. Update Technical Documentation (MANDATORY)

- [x] 17.1 Check that the invariants of `openspec/config.yaml` agree with the implementation: the six-term margin, the costs and the exception frozen at closing, and the three tables that are only added
- [x] 17.2 Update `readme.md`: the economic model, the data model of the three new tables and the new columns of `applied_rates` and `closed_flight_snapshots`, the four routes with their roles, the costs dialog, and the equivalence of names with the campaign engine
- [x] 17.3 Update `docs/deploy.md`: what the release's three migrations do to an existing database (zero costs and no exception on closed months), that a fixed cost of a closed month is refused, and that an extra cost or an exception reopens the review of every open month of the campaign; and check that `docs/product-description.md` still agrees with the specs after the implementation
