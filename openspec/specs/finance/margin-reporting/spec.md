# finance/margin-reporting Specification

## Purpose
How the calculated figures reach Finance: aggregated along the dimensions the business uses and labelled so that an accrual, an estimate and a settled result are never mistaken for one another.

## Requirements

### Requirement: Figures roll up along the business dimensions

The system SHALL aggregate margin and its component figures from flights by period, agency, advertiser and campaign type, where the period of a flight is the campaign period of its month. **Deferred**: in this cut only the roll-up by campaign and line inside `GET /margin` exists; the period, agency, advertiser and campaign-type roll-ups wait for the roll-up view (task 7.4).

#### Scenario: A period roll-up aggregates its flights
- **WHEN** a period roll-up is requested
- **THEN** revenue, media cost, rebate, platform cost and margin are the exact sums of the amounts of the flights of that period

#### Scenario: Aggregation is consistent with the detail
- **WHEN** a roll-up and its underlying flight figures are compared
- **THEN** the roll-up equals the sum of the detail

#### Scenario: Deliveries are joined to the flight by date range
- **WHEN** a roll-up is computed
- **THEN** each delivery counts toward a flight only if its date lies between `flight_start` and `flight_end` of a flight of its line
- **AND** the aggregation is done in the database, without fetching delivery rows into the application

### Requirement: Roll-ups are exportable

The system SHALL export a roll-up to Excel or CSV. **Deferred** (task 6.6).

#### Scenario: An export matches what is displayed
- **WHEN** a roll-up is exported
- **THEN** the exported figures match those displayed

### Requirement: Provisional figures are labelled as provisional

The system SHALL label a running flight, and any line, campaign or roll-up that includes one, as provisional, distinctly from a closed figure.

#### Scenario: A running flight is marked
- **WHEN** a running flight's figure is displayed
- **THEN** it carries a label identifying it as an accrual rather than a result

#### Scenario: A closed figure is not marked
- **WHEN** a closed flight's figure is displayed
- **THEN** it carries no provisional label

#### Scenario: A line mixing closed and running flights is provisional
- **WHEN** a line has one closed flight and one running flight
- **THEN** the line is labelled provisional and the closed flight within it is not

### Requirement: Negative-margin and zero-sale flights are flagged without altering totals

The system SHALL show a flight with a negative final margin as "Margen negativo" (`below_cost`) and a flight without a price as "Sin venta" (`zero_sale`), SHALL show on its line and its campaign how many of their flights are each, and SHALL keep the true value of every flagged flight in every total.

#### Scenario: A flagged flight is not blended away
- **WHEN** a line has one flight with a negative margin
- **THEN** the line shows one flight with "Margen negativo"
- **AND** its total includes that flight's negative margin

#### Scenario: Zero-sale flights are counted
- **WHEN** a line has one flight without a price
- **THEN** the line, its campaign and the totals each count one `zero_sale` flight

### Requirement: Every level carries the margin percentage

The system SHALL return `margin_pct` on every flight, line, campaign and on the totals, as a decimal string with two decimals or null when revenue is 0.

#### Scenario: The percentage is present at every level
- **WHEN** the margin is read
- **THEN** each flight, line, campaign and the totals carry `margin_pct`

#### Scenario: A level without revenue has none
- **WHEN** a level has revenue 0.00
- **THEN** its `margin_pct` is null

### Requirement: Every level carries the contracted revenue and a flight its accrued days

The system SHALL return `contracted_revenue` on every flight, line, campaign and on the totals: the sale contracted for the whole flight (contracted volume / 1000 × the line's CPM; for a `target` line, the sale of its target), as a decimal string with two decimals, rounded half up once, exactly like `revenue`. A carry-over never enters it. A line, a campaign and the totals carry the exact sum of the `contracted_revenue` of their flights. A flight SHALL also return `accrued_days` and `window_days` as integers: the contract days counted up to `as_of` and the days of its whole window, both ends included; they drive no amount. In a closed or pending-close flight `accrued_days` equals `window_days`; when its line is `committed`, its `revenue` is its billing (`finance/margin-calculation`), which equals `contracted_revenue` when it delivered at least its contracted volume and has no adjustment, is below it when it under-delivered, and may be above it with a billable carry-over or an adjustment; a `target` flight's `revenue` is its reported revenue, which may be above or below `contracted_revenue`. In a running flight `accrued_days` is below `window_days`. A flight that has not started does not appear, so it carries none.

#### Scenario: A closed flight accrues all its contracted revenue
- **WHEN** a closed or pending-close flight of a `committed` line that delivered its whole contracted volume and has no adjustment is read
- **THEN** its `revenue` equals its `contracted_revenue` and its `accrued_days` equals its `window_days`

#### Scenario: A closed flight that under-delivered bills less than it contracted
- **WHEN** a closed flight of a `committed` line with 1,000,000 contracted impressions at 5.00 € that delivered 700,000 is read
- **THEN** its `contracted_revenue` is "5000.00" and its `revenue` is "3500.00"

#### Scenario: A running flight shows how much of the sale it has accrued
- **WHEN** a running committed flight of 31 days with 9 elapsed days, a contracted revenue of 3100.00 at 5.00 € and 180,000 impressions delivered to date is read
- **THEN** `contracted_revenue` is "3100.00", `revenue` is "900.00", `accrued_days` is 9 and `window_days` is 31

#### Scenario: A line without a price has a contracted revenue of zero
- **WHEN** a flight of a line with a sale CPM of 0.00 is read
- **THEN** its `contracted_revenue` is "0.00" and so is its `revenue`

#### Scenario: Higher levels add the flights
- **WHEN** a line, a campaign or the totals are read
- **THEN** their `contracted_revenue` is the exact sum of the `contracted_revenue` of the flights below, with no further rounding

#### Scenario: Reading and closing agree
- **WHEN** the same flight is read before and after its month is closed
- **THEN** its `contracted_revenue`, `revenue`, `accrued_days` and `window_days` are the same

#### Scenario: A closed target flight earns what was reported, not its target
- **WHEN** the closed Deal flight with a target of 1,000,000 impressions at 5.00 € and a reported revenue of 4,400.00 € is read
- **THEN** its `contracted_revenue` is "5000.00", its `revenue` is "4400.00" and its `accrued_days` equals its `window_days`

### Requirement: Every level carries the delivered and the contracted impressions

The system SHALL return `delivered_impressions`, `contracted_impressions`, `delivered` and `delivery_metric` on every flight, line, campaign and on the totals.

- `delivered_impressions` is always the delivered impressions, an integer, whatever the channel. On a flight it is the sum of the line's daily deliveries inside the flight's window, the same figure the platform cost is computed from. A line, a campaign and the totals carry the exact sum of their flights.
- `delivery_metric` is the delivery metric of the line's channel, `impressions` or `ots`. Every line of a campaign shares one metric, so a flight, a line and a campaign each have exactly one.
- `contracted_impressions` is the contracted volume, an integer counted in that metric, and `delivered` the delivered volume in the same metric, a decimal string with four decimals. On a flight they are the flight's contracted volume and the line's delivery inside the flight's window; a line and a campaign carry the exact sums of their flights.
- On a closed flight the four are those its closing froze (`finance/margin-calculation`, requirement «A closed flight is read from its snapshot»), whatever the stored delivery, the line or the channel say afterwards; the levels above add the frozen figures.
- The totals mix campaigns. When every campaign below them shares one metric, they carry that metric and the exact sums of `contracted_impressions` and `delivered`. When they include more than one metric, their `delivery_metric`, `contracted_impressions` and `delivered` are null. A level below with flights whose own `delivery_metric` is null already mixes metrics, so a total that includes it is null in the same three fields; a level below with no flights does not count. This corrects the totals of change `2026-11-20-ctv-and-delivery-metric`, which took such a null for the absence of flights and carried the metric of the other campaigns with partial sums, so that they meet this requirement.

A delivery outside the flight's window is not counted. A flight that has not started does not appear, so it adds nothing. No amount changes.

#### Scenario: A flight returns what the line delivered inside its window
- **WHEN** a flight is read and its line also delivered on days before `flight_start` or after `flight_end`
- **THEN** its `delivered_impressions` and its `delivered` count only the days inside the window and its `contracted_impressions` is the flight's volume

#### Scenario: A line without a price still reports its volumes
- **WHEN** a flight of a line with a sale CPM of 0.00 is read
- **THEN** it carries its delivered and contracted volumes and its delivered impressions like any other

#### Scenario: A DOOH flight reports OTS and impressions separately
- **WHEN** a closed DOOH flight with 300,000 contracted OTS that delivered 280,000.50 OTS and 12,000 impressions is read
- **THEN** it carries `delivery_metric` `ots`, `contracted_impressions` 300000, `delivered` `"280000.5000"` and `delivered_impressions` 12000

#### Scenario: A CTV flight reports impressions in both fields
- **WHEN** a CTV flight with 200,000 contracted impressions that delivered 198,500 impressions is read
- **THEN** it carries `delivery_metric` `impressions`, `delivered` `"198500.0000"` and `delivered_impressions` 198500

#### Scenario: Higher levels add the flights exactly
- **WHEN** a line has several flights, or a campaign several lines
- **THEN** their `delivered_impressions`, `contracted_impressions` and `delivered` are the exact sums of the levels below
- **AND** they carry the one `delivery_metric` of their lines

#### Scenario: A DOOH campaign adds its OTS decimals
- **WHEN** a DOOH campaign has two lines whose flights delivered 280,000.50 OTS with 12,000 impressions and 1,499.25 OTS with 300 impressions
- **THEN** the campaign's `delivered` is `"281499.7500"`, its `delivered_impressions` is 12300 and its `delivery_metric` is `ots`

#### Scenario: Totals of one metric are summed
- **WHEN** the response holds only campaigns counted in impressions
- **THEN** the totals carry `delivery_metric` `impressions` and the exact sums of `contracted_impressions`, `delivered` and `delivered_impressions`

#### Scenario: Totals that mix metrics null the volumes
- **WHEN** the response holds the DOOH campaign above and a CTV campaign with 200,000 contracted and 198,500 delivered impressions
- **THEN** the totals carry `delivery_metric`, `contracted_impressions` and `delivered` as null
- **AND** their `delivered_impressions` is still summed: 12,300 plus 198,500, which is 210,800
- **AND** every amount of the totals is summed as before

#### Scenario: Reading and closing agree
- **WHEN** the same flight is read before and after its month is closed
- **THEN** its `delivered_impressions`, `contracted_impressions`, `delivered` and `delivery_metric` are the same

#### Scenario: Totals over a campaign that already mixes metrics are null
- **WHEN** the totals are computed over a campaign whose `delivery_metric` is null because its lines count in OTS and in impressions (a state registration refuses with `mixed_delivery_metrics`, but the totals do not assume), with 300,000 contracted OTS and 200,000 contracted impressions, and over a campaign counted in OTS with 5,000 contracted OTS that delivered 1,000 OTS
- **THEN** the totals carry `delivery_metric`, `contracted_impressions` and `delivered` as null, not `ots`, 5000 and `"1000.0000"`
- **AND** their `delivered_impressions` and every amount are still summed

#### Scenario: A restatement after closing leaves a closed flight's volumes
- **WHEN** a closed flight that delivered 700,000 impressions has 1,200,000 in its window after a restatement
- **THEN** it still carries `delivered_impressions` 700000 and `delivered` `"700000.0000"`, and so do the sums of its line and its campaign

### Requirement: Divergence from the legacy application is classified

The system SHALL support comparing a recalculated closed month line by line against the legacy figures, and SHALL require every difference to be attributed either to a known defect or to an implementation error. **Deferred** (tasks 8.3 to 8.5).

#### Scenario: Each difference is attributable
- **WHEN** a closed month is reconciled against the legacy application
- **THEN** every differing line is attributed to a named known defect or raised as an implementation error
- **AND** no difference is accepted as merely close enough

### Requirement: Reporting access is restricted to operations and finance

The system SHALL restrict margin reporting to users holding the `operations` or the `finance` role.

#### Scenario: A user without the role is forbidden
- **WHEN** a user holding neither `operations` nor `finance` requests a roll-up
- **THEN** the request is rejected as forbidden

### Requirement: The margin is read per campaign, line and flight

The system SHALL expose `GET /margin`, restricted to the `operations` and `finance` roles, returning campaigns, their lines and their flights with totals at every level, filtered by year, month and campaign, and SHALL include every campaign whatever its status. A closed flight's figures are those its closing froze; the delivery stored now only feeds its `delivery_change`.

#### Scenario: A closed flight reads what was frozen
- **WHEN** a flight with an `applied_rates` row is read
- **THEN** its state is `closed` and its rebate and platform rate are the frozen ones
- **AND** every amount, volume and flag it carries is the one frozen at closing, whatever was ingested afterwards

#### Scenario: A running flight is calculated and provisional
- **WHEN** a flight that has started and not ended is read
- **THEN** its state is `running` and it is provisional

#### Scenario: A flight that has ended and is not frozen is pending close
- **WHEN** a flight that has ended but has no frozen rates is read
- **THEN** its state is `pending_close` and it is provisional

#### Scenario: A flight that has not started is absent
- **WHEN** a flight starts after `as_of`
- **THEN** it does not appear

#### Scenario: A line with flights in different states
- **WHEN** a line has a closed flight and a running one
- **THEN** both appear, the line total is their sum and the line is provisional

#### Scenario: Filters narrow the result
- **WHEN** a year, a month or a campaign is given
- **THEN** only the matching flights appear

#### Scenario: An unknown campaign is not found
- **WHEN** the campaign filter names a campaign that does not exist
- **THEN** the response is 404 `campaign_not_found`

#### Scenario: Inactive campaigns are included
- **WHEN** a campaign is `inactive`
- **THEN** its flights appear

#### Scenario: Amounts are decimal strings
- **WHEN** any amount is serialised
- **THEN** it is a string such as `"3631.01"`, never a floating-point number

#### Scenario: Reading writes nothing
- **WHEN** `GET /margin` is called
- **THEN** no row of any table is created or changed

#### Scenario: Negative-margin flights are counted at every level
- **WHEN** a line or the totals include a flight with a negative final margin
- **THEN** the count of such flights is present at that level as `below_cost_count`

#### Scenario: A closed month reads the same after a reingestion
- **WHEN** a month is closed, its window is ingested again with different figures, and the margin is read
- **THEN** every flight, line, campaign and total of that month carries the same amounts, volumes, flags and counts as before the reingestion, except `delivery_changed`, `delivery_change` and `delivery_changed_count`

### Requirement: Errors under the margin routes are code and message

The system SHALL answer every error of a route under `/margin`, including a validation error, with a body of exactly `code` and `message`, and SHALL leave the error format of the other routes unchanged.

#### Scenario: A validation error under /margin
- **WHEN** a margin route receives an invalid month
- **THEN** the body has only `code` and `message`

#### Scenario: Other routes keep their format
- **WHEN** campaign registration receives an invalid body
- **THEN** the body still has `detail`

#### Scenario: Domain rule codes have distinct messages
- **WHEN** a bracket table is rejected for being empty and another for not starting at zero
- **THEN** the two messages differ

### Requirement: Every level carries the gross, the commitment and the counts of the two flags

The system SHALL return on every flight `volume_commitment`, `gross_revenue` (a decimal string with two decimals, null for a `committed` flight), `gross_differs_from_buyer_spend` and `data_cost_reported`. A line SHALL carry the `volume_commitment` of its line; a campaign and the totals SHALL carry the one commitment of their lines when they share it, and null otherwise. A line, a campaign and the totals SHALL carry `gross_revenue` as the exact sum of the gross of their target flights, null when they have none, and `gross_differs_count` and `data_cost_count` as the number of their flights carrying each flag. No amount changes because of them.

#### Scenario: The worked example reports its gross
- **WHEN** the closed Deal flight of 1,100,000 served impressions at 5.00 € is read
- **THEN** it carries `volume_commitment` `target`, `revenue` `"4400.00"`, `gross_revenue` `"5500.00"` and `margin` `"2750.00"`

#### Scenario: A committed flight has no gross
- **WHEN** a `committed` flight is read
- **THEN** its `gross_revenue` is null and neither flag is raised by the gross

#### Scenario: A campaign of both commitments
- **WHEN** a campaign has a `target` line and a `committed` line
- **THEN** its `volume_commitment` is null and its `gross_revenue` is the gross of the target line's flights

#### Scenario: The flags are counted at every level
- **WHEN** a line has one flight flagged `gross_differs_from_buyer_spend` and one flagged `data_cost_reported`
- **THEN** the line, its campaign and the totals carry `gross_differs_count` 1 and `data_cost_count` 1

### Requirement: The margin screen names a target line's sale and shows its gross

The system SHALL label the contracted revenue of a flight or a line whose commitment is `target` «Venta objetivo» instead of «Venta contratada», SHALL show its gross labelled «Bruto» next to its revenue, and SHALL show the two flags where the response raises them, labelled «Bruto distinto del gasto» and «Coste de datos». The margin percentage shown SHALL be the one the response carries, over revenue.

#### Scenario: A target line says Venta objetivo and shows its gross
- **WHEN** the margin screen shows the closed Deal flight of the worked example
- **THEN** it shows «Venta objetivo» 5.000,00 €, «Bruto» 5.500,00 € and the revenue 4.400,00 €

#### Scenario: The flags are labelled where raised
- **WHEN** a flight carries `gross_differs_from_buyer_spend` and `data_cost_reported`
- **THEN** the screen labels it «Bruto distinto del gasto» and «Coste de datos»

### Requirement: Every level reports a delivery that changed after closing

The system SHALL return on every flight `delivery_changed`, true only for a closed flight flagged by the check of `finance/margin-calculation`, and `delivery_change`, null for a flight that is not closed and, for a closed flight, an object with:

- `delivered_difference`, a decimal string with four decimals, in the unit of the flight's `delivery_metric`;
- `delivered_impressions_difference`, an integer;
- `media_cost_difference`, a decimal string with two decimals;
- `reported_revenue_difference` and `buyer_spend_difference`, decimal strings with two decimals for a `target` flight and null for a `committed` one;
- `billable_difference`, a decimal string with four decimals, and `billing_difference`, a decimal string with two decimals, for a `committed` flight closed with this change, and null for a `target` flight and for a flight closed before it;
- `current_margin` and `margin_difference`, decimal strings with two decimals.

Every difference is the current value less the frozen one. The response SHALL describe these fields as informative: the current margin uses the closing's rebate and rates, the cap and billing basis frozen at closing, and only the delivery changes; no amount or total adds it. A line, a campaign and the totals SHALL carry `delivery_changed_count`, the number of their flights flagged `delivery_changed`. No amount, volume, flag or other count of any level changes because of them.

#### Scenario: The restated committed flight of the example reports its change
- **WHEN** the committed flight of 1,000,000 contracted impressions closed at a revenue of 3,500.00 € and a margin of 725.00 € is read after 28 November was restated with 500,000 more impressions and 1,800.00 € more media cost
- **THEN** it carries `revenue` `"3500.00"`, `margin` `"725.00"`, `media_cost` `"1200.00"`, `platform_cost` `"700.00"`, `billable` `"700000.0000"` and `delivered_impressions` 700000, as frozen
- **AND** it carries `delivery_changed` true and `delivery_change` with `delivered_impressions_difference` 500000, `delivered_difference` `"500000.0000"`, `billable_difference` `"300000.0000"`, `billing_difference` `"1500.00"`, `media_cost_difference` `"1800.00"`, `reported_revenue_difference` and `buyer_spend_difference` null, `current_margin` `"-75.00"` and `margin_difference` `"-800.00"`
- **AND** its line, its campaign and the totals carry `delivery_changed_count` 1 and add 725.00 € to their margin

#### Scenario: A closed flight whose delivery did not change
- **WHEN** a closed flight's stored delivery is the one it was closed with
- **THEN** it carries `delivery_changed` false and `delivery_change` with every difference zero and `current_margin` equal to its `margin`

#### Scenario: A flight that is not closed carries no change
- **WHEN** a running flight or a flight pending close is read
- **THEN** it carries `delivery_changed` false and `delivery_change` null

#### Scenario: A target flight reports its revenue and spend differences
- **WHEN** the restated Deal flight of `finance/margin-calculation` is read
- **THEN** its `delivery_change` carries `reported_revenue_difference` `"800.00"`, `buyer_spend_difference` `"1000.00"`, `billable_difference` and `billing_difference` null, `current_margin` `"3350.00"` and `margin_difference` `"600.00"`

#### Scenario: A flight closed before this change has no billing difference
- **WHEN** a committed flight closed before this change is read
- **THEN** its `billable_difference` and `billing_difference` are null and its current margin keeps its frozen revenue

#### Scenario: The fields describe the current margin as informative
- **WHEN** the response schema of `GET /margin` is read
- **THEN** the description of `delivery_change` and of `current_margin` says that the current margin uses the closing's rebate, rates, cap and billing basis with today's delivery, and that no amount or total adds it

### Requirement: The margin screen labels a flight that changed after closing

The system SHALL show «Cambió tras el cierre» on a flight that carries `delivery_changed`, and on a line, a campaign or the period the number of their flights that carry it, like the other flags. Next to the flight's label it SHALL show the differences and the current margin as the response gives them, stating that this margin uses the rebate and the rates of the closing and that only the delivery changed. The screen SHALL compute no figure: every amount and every difference is the response's.

#### Scenario: A changed flight is labelled with its current margin
- **WHEN** the margin screen shows the restated committed flight of the example
- **THEN** it shows its margin 725,00 € and the label «Cambió tras el cierre» with the current margin −75,00 €, the differences of the response and the note that the rebate and the rates are the closing's

#### Scenario: The count reaches the line, the campaign and the period
- **WHEN** a line holds one flight that carries `delivery_changed`
- **THEN** the line, its campaign and the period show «Cambió tras el cierre» counting one flight

#### Scenario: An unchanged or open flight shows no label
- **WHEN** a flight carries `delivery_changed` false
- **THEN** no «Cambió tras el cierre» label is shown for it

### Requirement: Every flight carries its billable volume and its billing basis

The system SHALL return on every flight of `GET /margin`:

- `billable`, a decimal string with four decimals in the unit of its `delivery_metric`: the billable volume its revenue was computed on (`finance/margin-calculation`), to date for a running flight; null for a `target` flight, for a flight whose billing is a custom amount, and for a flight closed before this change;
- `billing_basis`: `minimum` when the rule of the lesser applies, `delivered`, `contracted` or `custom` when an adjustment is in force (`finance/billing-adjustment`), `reported` for a `target` flight, and null for a flight closed before this change.

A line, a campaign and the totals SHALL NOT sum `billable`. No amount changes because of these fields.

#### Scenario: An under-delivered flight reports its billable volume
- **WHEN** the closed committed flight of 1,000,000 contracted impressions that delivered 700,000, with no adjustment, is read
- **THEN** it carries `billable` `"700000.0000"` and `billing_basis` `minimum`

#### Scenario: An adjusted flight names its basis
- **WHEN** a pending-close committed flight with an adjustment to its contracted volume is read
- **THEN** it carries `billing_basis` `contracted` and `billable` equal to its cap: its contracted volume, plus its carry-over when the carry-over is billable

#### Scenario: A target flight bills what was reported
- **WHEN** the closed Deal flight of the worked example is read
- **THEN** it carries `billable` null and `billing_basis` `reported`

### Requirement: The margin screen names the billing

The system SHALL label the revenue of a flight that has ended, closed or pending close, «Facturable», and the revenue of a running flight «Facturable a la fecha», instead of «Devengado», whatever its commitment. A line, a campaign or the period that includes a running flight SHALL label its revenue «Facturable a la fecha», and «Facturable» otherwise. The screen SHALL show the billing basis of an adjusted flight, labelled «Ajustado», and SHALL compute no figure.

#### Scenario: An ended flight says Facturable
- **WHEN** the margin screen shows a pending-close committed flight with a revenue of 3,500.00 €
- **THEN** its revenue is labelled «Facturable» 3.500,00 €

#### Scenario: A running flight says Facturable a la fecha
- **WHEN** the margin screen shows a running flight and its line
- **THEN** the flight's revenue and the line's are labelled «Facturable a la fecha»

#### Scenario: An adjusted flight is labelled
- **WHEN** a flight carries `billing_basis` `custom`
- **THEN** the screen labels it «Ajustado»

### Requirement: Every level carries the extra cost and the fixed cost

The system SHALL return, in `GET /margin`, `extra_cost` and `fixed_cost` on every flight, as decimal strings with two decimals (`finance/campaign-costs`), and on every line, campaign and the totals as the exact sums of those of their flights. A flight's `rates` SHALL carry `extra_rate`, the extra rate it was priced with (the frozen one for a closed flight), and `rebate_exception`, the campaign exception it was priced with, with its `mode`, its `rate` and its `counts_towards_counter`, or null when the ladder priced it (`finance/rebate-exception`); its `rebate_step` is then 0. A flight's `rates.effective_rebate_rate` SHALL be a decimal string with six decimals, as the other rates of the response, whether the flight is running, pending close or closed. A closed flight's `delivery_change` SHALL carry `extra_cost_difference`. The fixed cost reaches the margin of the month filtered: a read of October carries October's fixed cost and no other month's.

#### Scenario: The worked flight reports its costs
- **WHEN** the committed flight with an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost of 500.00 € is read
- **THEN** it carries `extra_cost` `"350.00"`, `fixed_cost` `"500.00"`, `margin` `"-125.00"` and `rates.extra_rate` `"0.500000"`
- **AND** its line, its campaign and the totals add both

#### Scenario: A flight without costs carries zeros
- **WHEN** a flight of a campaign with no extra cost and no fixed cost is read
- **THEN** it carries `extra_cost` `"0.00"`, `fixed_cost` `"0.00"`, `rates.extra_rate` `"0.000000"` and `rates.rebate_exception` null

#### Scenario: An exempted flight reports its exception
- **WHEN** a flight of a campaign with a fixed rate of 0.05 that does not count is read
- **THEN** its `rates.rebate_step` is 0 and its `rates.rebate_exception` carries `mode` `fixed_rate`, `rate` `"0.050000"` and `counts_towards_counter` false

#### Scenario: The effective rebate rate has six decimals in every state
- **WHEN** a running flight, a flight pending close and a closed flight, each priced at 10 %, are read
- **THEN** each carries `rates.effective_rebate_rate` `"0.100000"`

#### Scenario: A campaign's fixed cost appears whole in its month
- **WHEN** October 2026 of a campaign whose three October flights have started and share a fixed cost of 1,000.00 € is read with the filter of October
- **THEN** the campaign carries `fixed_cost` `"1000.00"`

### Requirement: The margin screen shows and records the costs of a campaign

The system SHALL show on the margin screen, at every level, «Coste extra» and «Coste fijo» beside «Coste de plataforma», and on a flight priced by an exception, beside its rebate, «Sin extraprima» or «Tasa fija» with its rate as a percentage («Tasa fija 5 %», with a no-break space before the sign), followed by «, no suma al contador» when it does not count («Tasa fija 5 %, no suma al contador»). Each campaign SHALL offer «Costes de la campaña», showing the fixed cost of each month, the extra rate and the rebate exception in force, each with its history, its concept or reason, its author by name and its moment. To a user holding `operations` it SHALL offer the three forms, each with its concept or reason required: the fixed cost of a month, the extra rate, and the exception with «Según escala», «Sin extraprima» and «Tasa fija» and, for the last two, «Suma al contador anual de extraprima». The form of the extra cost SHALL carry the help text «Solo para costes que el DSP no incluye en su propio coste, como una activación de audiencia que se paga aparte. El coste de Adform ya incluye su comisión y los costes de datos de Equativ se muestran aparte: no los repitas aquí.». A user holding `finance` SHALL see the dialog without the forms. A refusal SHALL be shown with a message in Spanish, «El mes ya está cerrado: su coste fijo no se puede cambiar.» for 409 `month_closed`. No screen computes an amount, a split or a rebate.

#### Scenario: An exempted flight names its exception beside its rebate
- **WHEN** a flight of a campaign with a fixed rate of 0.05 that does not count is shown
- **THEN** its rebate is followed by «Tasa fija 5 %, no suma al contador»

#### Scenario: Operations records a fixed cost from the screen
- **WHEN** a user holding `operations` records a fixed cost of 1,000.00 € for October with a concept in «Costes de la campaña»
- **THEN** the dialog shows it in force with the user's name and the moment, and the margin read again shows the campaign's «Coste fijo» of October
- **AND** the dialog and the campaign stay open while the margin is read again, so the next cost is recorded without opening them again

#### Scenario: Finance reads the costs without changing them
- **WHEN** a user holding `finance` opens «Costes de la campaña»
- **THEN** the costs, the exception and their histories are shown and no form is offered

#### Scenario: The extra cost form explains what it is for
- **WHEN** a user holding `operations` opens the form of the extra cost
- **THEN** it shows the help text that the extra cost is only for costs the DSP does not include in its own cost

#### Scenario: A closed month refuses the fixed cost with its reason
- **WHEN** a fixed cost is recorded from the screen for a month that holds a closing header
- **THEN** the screen shows «El mes ya está cerrado: su coste fijo no se puede cambiar.» and nothing changes

### Requirement: Every level carries the target margin and its check

The system SHALL return, in `GET /margin`, on every flight its `target_margin_pct` (a decimal string with two decimals, or null), its `target_margin_source` (`line`, `campaign`, `default` or null) and its `target_check` (`below_target`, `on_target`, `no_target`, `no_revenue`, `insufficient_volume` or `measurement_campaign`), as `finance/target-margin` defines them; a closed flight SHALL carry the target, the source and the measurement flag frozen with it. Every line, campaign and the totals SHALL carry `target_margin_pct`, `evaluated_margin_pct`, `target_check` (`below_target`, `on_target` or `not_evaluated`), `target_check_provisional`, `below_target_count` and `target_evaluated_count`. Every campaign SHALL carry `measurement_campaign`: the flag in force when the margin is read, except that a campaign whose flights in the response are all closed SHALL carry the flag frozen with them (true when any of them carries it), so that reading a closed month never depends on a value recorded after the closing. None of these fields SHALL change any amount, flag or total the response already carries.

#### Scenario: A flight below its target reports it
- **WHEN** the running `Directo` flight with a revenue of 10,000.00 €, a margin of 3,800.00 € and the `display` default of 40.00 is read
- **THEN** it carries `target_margin_pct` `"40.00"`, `target_margin_source` `default` and `target_check` `below_target`
- **AND** its line and its campaign each carry `below_target_count` 1

#### Scenario: A flight closed with a target reads the frozen one
- **WHEN** a flight closed with a target of 35.00 from its campaign is read after the campaign's target changed to 30.00
- **THEN** it carries `target_margin_pct` `"35.00"` and `target_margin_source` `campaign`

#### Scenario: A measurement campaign is marked and not evaluated
- **WHEN** a measurement campaign is read
- **THEN** it carries `measurement_campaign` true, its flights carry `target_check` `measurement_campaign` and its `target_check` is `not_evaluated`

#### Scenario: A closed campaign keeps its measurement flag
- **GIVEN** a campaign whose flights are all closed and that was a measurement campaign at the closing
- **WHEN** the measurement mark is removed and the campaign is read
- **THEN** it still carries `measurement_campaign` true and its flights still carry `target_check` `measurement_campaign`

#### Scenario: A campaign with a flight not closed carries the flag in force
- **GIVEN** a campaign with a closed flight frozen as a measurement flight and a flight not closed
- **WHEN** the measurement mark is removed and the campaign is read
- **THEN** it carries `measurement_campaign` false, its closed flight keeps `target_check` `measurement_campaign` and its flight not closed is evaluated

#### Scenario: The amounts do not move
- **WHEN** the margin of a period is read before and after this change with the same data
- **THEN** every amount, percentage, flag and count it carried before is unchanged

### Requirement: Every level carries the margin before the platform cost

The system SHALL return, on every flight, line, campaign and the totals, `margin_before_platform_cost`, its margin plus its platform cost, both already rounded, as a decimal string with two decimals, and `margin_before_platform_cost_pct`, that margin over revenue in percentage points with two decimals, half up, null when revenue is 0. It SHALL be read from the snapshot for a closed flight. It is never compared with the target margin.

#### Scenario: The worked flight without its platform cost
- **WHEN** a flight with a revenue of 10,000.00 €, a platform cost of 300.00 € and a margin of 3,800.00 € is read
- **THEN** it carries `margin_before_platform_cost` `"4100.00"` and `margin_before_platform_cost_pct` `"41.00"`
- **AND** its `target_check` is decided on its `margin_pct` of `"38.00"`

#### Scenario: Levels add it
- **WHEN** a line has two flights with margins before the platform cost of 4,100.00 € and 1,000.00 €
- **THEN** the line carries `margin_before_platform_cost` `"5100.00"`

### Requirement: The margin screen shows the target margin and its warning

The system SHALL show on the margin screen, beside each flight's margin, «Objetivo» with its target margin as a percentage and its source («Línea», «Campaña» or «Por defecto»), and «Bajo objetivo» as a flag of a flight whose check is `below_target`, marked provisional like its margin while the flight runs. Each line, campaign and period SHALL show its weighted target, its evaluated margin and how many of its flights are below their target. Every level SHALL show «Margen sin coste de plataforma» with its percentage beside the margin. A measurement campaign SHALL be labelled «Medición» and show no «Bajo objetivo». A flight that is not evaluated SHALL say why: «Sin objetivo», «Sin ingreso» or «Volumen insuficiente». The screen SHALL compute no figure and no check: every percentage is shown as the API returns it, with its two decimals, and it adds no column to the tables of the screen.

#### Scenario: A flight below its target is flagged on the screen
- **WHEN** the running flight at 38 % against a default of 40 % is shown
- **THEN** it shows «Objetivo 40,00 % · Por defecto» and «Bajo objetivo», marked provisional

#### Scenario: The margin before the platform cost is shown
- **WHEN** the same flight is shown
- **THEN** it shows «Margen sin coste de plataforma» 4.100,00 € and 41,00 %

#### Scenario: Business and trading never see it
- **WHEN** a user holding only `business`, or only `trading`, opens the application
- **THEN** no screen shows «Objetivo», «Bajo objetivo» or «Margen sin coste de plataforma»
