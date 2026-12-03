# finance/rebate-accrual Specification

## Purpose
The annual accumulation the brackets are measured against: which counter a flight's revenue feeds, in what order the year's euros are consumed, and how the rate is frozen when a month is closed.

## Requirements

### Requirement: Volume accumulates per counter, channel and year

The system SHALL accumulate annual revenue against a counter keyed on holding group, agency or none, channel and the calendar year of `flight_start`, and SHALL keep each channel's counter independent. The agency slot is filled only when the schedule that priced the flight is an agency exception, so that a flight accrues on the counter of the schedule that priced it. The key is derived from the resolved schedule; no state outside the inputs is read. A flight priced by its campaign's rebate exception (`finance/rebate-exception`) keeps the counter the ladder would give it, and its revenue is accumulated on it only when the exception counts towards the counter.

Platform type, as `rebate-schedule` calls the key of a schedule, and channel are the same value: the channel of the campaign line.

#### Scenario: Channels do not help each other reach a bracket
- **WHEN** an agency group spends in two channels
- **THEN** each channel has its own annual counter
- **AND** revenue in one does not advance the bracket of the other

#### Scenario: One group can sit in several brackets at once
- **WHEN** a group's channels have accumulated different revenue
- **THEN** each channel resolves to its own bracket independently

#### Scenario: An agency exception accrues on the agency's own counter
- **WHEN** a flight is priced by an agency exception
- **THEN** its revenue advances the counter of that agency, channel and year
- **AND** it does not advance the counter of the agency's group

#### Scenario: An exception without a channel has one counter per channel
- **WHEN** an agency exception covers every channel and the agency has flights in two channels
- **THEN** each channel advances its own counter of that agency

#### Scenario: Flights never cross years
- **WHEN** a flight is assigned to a counter
- **THEN** its year is the year of `flight_start`
- **AND** a flight cannot end in a different year, because it lies inside one calendar month

#### Scenario: An exempted campaign that does not count leaves its counter where it was
- **WHEN** a flight of a campaign whose exception does not count towards the counter is closed with a revenue of 8,000.00 € on a counter at 95,000 €
- **THEN** the counter of its group, channel and year stays at 95,000 €

### Requirement: Attribution is chronological and marginal

The system SHALL apply the closed flights of a counter in chronological order of `flight_start`, breaking ties by flight id, SHALL charge each flight the marginal brackets that its own revenue falls into, except a flight priced by its campaign's rebate exception, which is charged the exception's rate or none and advances the position by its revenue only when the exception counts (`finance/rebate-exception`), and SHALL leave already-accrued flights untouched when a later flight crosses a threshold.

#### Scenario: A crossing is forward-only
- **WHEN** cumulative revenue crosses a bracket threshold
- **THEN** flights from that point onward accrue at the higher marginal rate
- **AND** flights already accrued keep the rate they were accrued at

#### Scenario: A flight straddling a threshold blends
- **WHEN** a flight's revenue spans a bracket boundary
- **THEN** each portion accrues at its own bracket's rate
- **AND** the flight's effective rate is the blend

#### Scenario: The order of the input does not matter
- **WHEN** the same closed flights are given in any order
- **THEN** the positions and rebates are identical

#### Scenario: Ties are broken by id
- **WHEN** two flights of the same counter have the same `flight_start`
- **THEN** the one with the lower id is applied first

#### Scenario: An exempted flight takes its place in the order
- **WHEN** a counter at 95,000 € with brackets of 10 % up to 100,000 € and 15 % above applies, in order, an exempted flight of 8,000 € at a fixed rate of 5 % that counts and a flight of 2,000 € priced by the brackets
- **THEN** the first is charged 400 € and leaves the position at 103,000 €, and the second is charged 300 € at 15 %

### Requirement: A closed month does not move

The system SHALL read a closed flight only from what its closing froze: the rates and the rebate of its `applied_rates` row, and every amount, volume, flag, billing basis, carry-over and line attribute of its snapshot (requirement «Closing a month freezes the billing and the rates of every flight it covers»). It SHALL NOT recompute a closed flight's figures from the stored delivery, the masters, the campaign, the adjustments or the carry-overs, SHALL never update or delete a row of `applied_rates`, of the snapshots, of the closing headers, of the adjustments or of the reviews, and SHALL NOT let a later change of a schedule, a bracket, a platform rate, a channel's delivery metric, the stored delivery, an adjustment or a carry-over alter a closed flight, its line, its campaign or any total. The stored delivery of a closed month keeps being replaced by the ingestion and removed by unlinking a line (`delivery/delivery-ingestion`); it only feeds the warning that the delivery changed after closing (`finance/margin-calculation`).

#### Scenario: Editing a master after closing leaves the margin unchanged
- **WHEN** a rebate schedule is edited after a month was closed
- **THEN** the margin of every flight of that month is unchanged

#### Scenario: A running flight is calculated on the fly
- **WHEN** a running flight is read
- **THEN** it is calculated from the rates in force and nothing is written
- **AND** its rebate is computed against the counter position given by the closed flights, without advancing it

#### Scenario: A restated reported revenue does not move a closed target flight
- **WHEN** Equativ restates the impressions, the buyer's spend and the reported revenue of a day of a target flight whose month is closed, and the window is ingested again
- **THEN** the flight's revenue, gross, rebate, platform cost, margin, delivered volumes and flags are those frozen at closing
- **AND** the flight carries `delivery_changed`

#### Scenario: A restated cost does not move a closed committed flight
- **WHEN** a committed Adform flight of November with 1,000,000 contracted impressions at 5.00 €, a flat rebate of 25 % and a platform rate of 1.00 € was closed on 1 December with 700,000 delivered impressions and a media cost of 1,200.00 €, a revenue of 3,500.00 € and a margin of 725.00 €, and the run of 3 December restates 28 November with 500,000 more impressions and 1,800.00 € more media cost
- **THEN** the flight's revenue is still 3,500.00 €, its media cost 1,200.00 €, its platform cost 700.00 € and its margin 725.00 €
- **AND** it carries `delivery_changed`, with a current margin of −75.00 € that no total adds

#### Scenario: Unlinking a line does not move its closed flights
- **WHEN** the only mapping of a line with a closed flight is removed with its delivery
- **THEN** the closed flight's figures are those frozen at closing

#### Scenario: A change of a channel's delivery metric does not move a closed flight
- **WHEN** the delivery metric of a channel changes after a flight of a line on that channel was closed
- **THEN** the closed flight still reports the metric, the contracted volume and the delivered volume frozen at closing

#### Scenario: A closed flight refuses an adjustment and its month a carry-over
- **WHEN** an adjustment is requested for a frozen flight, or a carry-over for a flight whose month is closed
- **THEN** the request is rejected with 409 and nothing is written

### Requirement: Accrued and settled are distinct quantities

The system SHALL hold what has been accrued separately from what has been settled with the agency, and SHALL report the difference. **Deferred**: storing the settled amount is outside this cut (task 1.3); the frozen rebate of the closed flights is the accrued amount.

#### Scenario: Accrual does not imply payment
- **WHEN** a flight is closed and accrues rebate
- **THEN** no settled amount is created or changed

### Requirement: Margin is provisional until the year closes

The system SHALL mark any running flight, and any total that includes one, as an estimate, because the rate applied depends on volume not yet delivered.

#### Scenario: A running figure is marked provisional
- **WHEN** a margin that includes a running flight is reported
- **THEN** it is presented as an estimate rather than a settled result

### Requirement: Restatement and replay are not part of this cut

The system SHALL, in this cut, leave a closed flight untouched when a schedule changes, when a campaign is added, revised or removed with an earlier date, or when an agency exception is created or removed. Restating the year, replaying a counter and recalculating a closed month on purpose are **deferred** (tasks 4.6 to 4.10), and so are the restatement of counters already frozen when an exception is created or removed mid-year and the tests of sibling agencies (tasks 4.4 and 4.8).

#### Scenario: A schedule change after closing does not restate
- **WHEN** a schedule changes in May after January to April were closed
- **THEN** the frozen rows of January to April are unchanged

### Requirement: The engine accepts opening positions

The system SHALL let the rebate engine take, as an optional input that is empty by default, the opening position of each counter, and SHALL return exactly the same results as before when it is empty.

#### Scenario: An empty opening is the previous behaviour
- **WHEN** the engine is called with no opening positions
- **THEN** every result is identical to the result of the engine without the parameter

#### Scenario: An opening position shifts the counter
- **WHEN** a counter opens at 90,000 € and a flight of 30,000 € follows, with brackets of 15 % up to 100,000 € and 20 % above
- **THEN** the flight's position before is 90,000 € and its rebate is 5,500 €

### Requirement: The rebate base of a target flight is its served gross

The system SHALL price the rebate of a flight whose line is `target` on its served gross (served impressions inside its window / 1000 × the line's sale CPM, rounded to two decimals), never on its reported revenue or its target, at the rate of its campaign's rebate exception when it has one, and SHALL advance its counter by that gross when it is closed, unless that exception does not count towards the counter (`finance/rebate-exception`). Its counter is the one of its channel like any other flight's, so `Deal` flights accrue on the `Deal` counter.

#### Scenario: The worked example accrues on its gross
- **WHEN** the closed Deal flight with a gross of 5,500.00 € and a reported revenue of 4,400.00 € is priced at a flat 10 %
- **THEN** its rebate is 550.00 €
- **AND** closing its month advances its `Deal` counter by 5,500.00 €

#### Scenario: The gross, not the target, crosses a bracket
- **WHEN** a `Deal` counter stands at 95,000 €, the brackets are 10 % up to 100,000 € and 15 % above, and a closed target flight has a gross of 10,000 € against a target worth 8,000 €
- **THEN** 5,000 € accrue at 10 % and 5,000 € at 15 %, a rebate of 1,250 €

### Requirement: A running flight is priced on its billing to date without advancing the counter

The system SHALL compute the rebate of a running flight from the position given by all the closed flights of its counter, or from its campaign's rebate exception when it has one (`finance/rebate-exception`), on its billing to date when its line is `committed` and on its gross up to `as_of` when its line is `target`, and SHALL NOT advance the counter. Neither rebate is pro-rated by elapsed days. A closed flight read before the month is closed takes its position from the closed flights only, which can differ from the position it will be frozen with when a running flight of the same counter started earlier; this is a documented limitation.

#### Scenario: A running flight does not advance the counter
- **WHEN** a running flight and a later closed flight belong to the same counter
- **THEN** the closed flight's position does not include the running flight's billing

#### Scenario: A running committed flight is priced on its billing to date
- **WHEN** a running committed flight has billed 450.00 € to date and its rate is a flat 20 %
- **THEN** its rebate is 90.00 €, not pro-rated by its elapsed days, and its counter does not move

#### Scenario: A running target flight is priced on its gross to date
- **WHEN** a running target flight has a gross of 2,000.00 € up to `as_of` and a flat rate of 10 %
- **THEN** its rebate is 200.00 €, not pro-rated, and its counter does not move

### Requirement: Closing a month freezes the billing and the rates of every flight it covers

The system SHALL expose `POST /margin/closings`, restricted to the `operations` and `finance` roles, taking a year and a month, which SHALL resolve and freeze in `applied_rates` the rates of every flight that ended in that month, one row per flight with a foreign key to the flight, and SHALL be idempotent. The row SHALL also hold the flight's revenue and its rebate base as computed at closing: for a `committed` flight both are its billing, and for a `target` flight its reported revenue and its gross. Rows frozen before this change keep both empty for a `committed` flight.

The closing SHALL check, in this order, and write nothing when one fails:

1. no earlier month of the same year has an ended flight without frozen rates, or 409 `previous_month_open` naming the earliest one;
2. no campaign with flights in the month is in progress (`finance/monthly-review`), or 409 `month_not_reviewed` whose message names the month and each campaign in progress or pending review. A campaign with a flight of the month that has not ended is in progress, so a month cannot be closed before its last flight has ended; this comes before the delivery, which cannot include the month's last day while a flight of it runs;
3. for each DSP of the lines of the month's ended and unfrozen flights, whatever their commitment, a succeeded ingestion batch has a window that includes the month's last day, or 409 `month_delivery_not_loaded` naming the month and the DSP;
4. every campaign with flights in the month is reviewed or closed (`finance/monthly-review`), or 409 `month_not_reviewed` whose message names the month and each campaign pending review.

For every flight it freezes, the closing SHALL also store one snapshot, tied one to one to its `applied_rates` row, holding the figures the closing computed for it, which are the figures its pending-close read showed: its revenue, contracted revenue, media cost, rebate, platform cost and margin, each rounded to two decimals as the margin rounds them, and its gross when its line is `target` and none when it is `committed`; its billing basis (`minimum`, `delivered`, `contracted` or `custom` for a `committed` flight, `reported` for a `target` one), the adjustment in force when there is one, its billable volume (four decimals, none for a `target` flight or a `custom` billing), its carry-over (an integer, zero when it has none) and whether the carry-over is billable; the delivery they were computed on, which is its delivered impressions, its delivered volume in the unit of its metric, and the sums of its media cost, reported revenue, buyer's spend and data costs inside its window; its flags `gross_differs_from_buyer_spend` and `data_cost_reported`; and its line's delivery metric, sale CPM, contracted volume and volume commitment. A snapshot stored before this change has no billing basis, billable volume, carry-over or adjustment.

Every closing that freezes at least one flight SHALL record one closing header naming the month, the moment of the closing, the user who requested it, its `as_of` and, for each DSP of the lines of the flights it froze, the latest succeeded ingestion batch of that DSP at that moment; a DSP without a succeeded batch is not named. Each snapshot SHALL name the header of the closing that wrote it. A closing that freezes no flight SHALL write no header. A month is closed when it holds at least one header; a month may hold several, when a flight is registered in it after it was closed and a later closing freezes it. The response SHALL carry `year`, `month`, `closed` (the flights frozen by this request), `already_closed` (the flights of the month frozen before it) and `closings` (the headers the month holds after it), all integers. Rates, snapshots and header of one closing SHALL be written together or not at all.

#### Scenario: Closing writes one row per ended flight
- **WHEN** a reviewed month with 12 flights that have ended is closed
- **THEN** 12 `applied_rates` rows are created, one per flight
- **AND** each holds the schedule and step, the source year, the agency flag, the effective rebate rate, the counter position before the flight, the platform rate, the revenue, the rebate base and the closing time

#### Scenario: Closing writes one snapshot per frozen flight and one header
- **WHEN** a reviewed month with 12 flights that have ended is closed
- **THEN** 12 snapshots are created, one per `applied_rates` row, and one closing header names the month, the moment, the user and the `as_of`
- **AND** the response is `closed` 12, `already_closed` 0 and `closings` 1

#### Scenario: The snapshot holds what the pending-close read showed
- **WHEN** a month's flights are read as pending close and the month is then closed
- **THEN** each snapshot holds the revenue, contracted revenue, media cost, rebate, platform cost, margin, gross, billable volume, billing basis, carry-over and its flag, delivered impressions, delivered volume, flags, delivery metric, sale CPM, contracted volume and commitment that the pending-close read showed for its flight

#### Scenario: A committed flight freezes its billing
- **WHEN** the month of the committed flight of 1,000,000 contracted impressions at 5.00 € that delivered 700,000, with a flat rebate of 25 %, is closed
- **THEN** its `applied_rates` row holds a revenue and a rebate base of 3,500.00 € and a rebate of 875.00 €
- **AND** its snapshot holds a revenue of 3,500.00 €, a contracted revenue of 5,000.00 €, a billable volume of 700,000.0000, the billing basis `minimum`, a carry-over of 0 not billable, no gross and no adjustment
- **AND** its counter advances by 3,500.00 €

#### Scenario: A committed flight's snapshot has no gross
- **WHEN** a month holding a committed flight is closed
- **THEN** that flight's snapshot holds no gross, and a target flight's snapshot of the same month holds its gross

#### Scenario: An adjusted flight freezes its adjustment
- **WHEN** a month is closed while a flight's billing is adjusted to a custom amount of 4,200.00 €
- **THEN** its snapshot holds a revenue of 4,200.00 €, the billing basis `custom`, no billable volume and the adjustment in force

#### Scenario: The header names the latest succeeded batch of each DSP
- **WHEN** a month whose ended flights are on Adform and on Equativ is closed, and each DSP has failed and succeeded batches
- **THEN** its header names, for Adform and for Equativ, the latest succeeded batch of that DSP at the moment of the closing
- **AND** a failed batch is never named

#### Scenario: Closing twice changes nothing
- **WHEN** a month that is already closed is closed again
- **THEN** no row is created, none is updated, and the response reports the flights as already closed
- **AND** no header is added and `closings` is still 1

#### Scenario: A flight registered in a closed month is closed by a second closing
- **WHEN** a flight of a month already closed is registered afterwards, has ended, its campaign is reviewed, and the month is closed again
- **THEN** that flight gets its `applied_rates` row and its snapshot under a second header
- **AND** the response is `closed` 1, the earlier flights are `already_closed`, and `closings` is 2
- **AND** the flights frozen by the first closing are unchanged

#### Scenario: A month with a running flight is not closed
- **WHEN** a month is closed and one of its flights has not ended, while another flight of it has ended and its DSP has not loaded the month's last day
- **THEN** the request is rejected with 409 `month_not_reviewed`, naming that flight's campaign as in progress and the ended campaign as pending review, not with `month_delivery_not_loaded`
- **AND** no flight of the month gets a row

#### Scenario: An ended month waits for its DSPs before its reviews
- **WHEN** every flight of a month has ended, a campaign is pending review and the DSP of one of its lines has not loaded the month's last day
- **THEN** the request is rejected with 409 `month_delivery_not_loaded` naming that DSP
- **AND** once the DSP has loaded it, the request is rejected with 409 `month_not_reviewed` naming the campaign

#### Scenario: A month with a campaign pending review is not closed
- **WHEN** every flight of October 2026 has ended, campaign A is reviewed and campaign B is pending review
- **THEN** closing October is rejected with 409 `month_not_reviewed` whose message names October 2026 and campaign B, and nothing is written
- **AND** once B is reviewed, the month closes

#### Scenario: Months close in order
- **WHEN** a month is closed while an earlier month of the same year has ended flights without a row
- **THEN** the request is rejected with 409 `previous_month_open` and nothing is written
- **AND** the message names the earliest month that blocks it

#### Scenario: A month with no ended flights closes nothing
- **WHEN** a month with no flight is closed
- **THEN** the response is 200 with zero flights closed and nothing is written
- **AND** no header is written and `closings` is 0

#### Scenario: The month's flights reach the engine in order
- **WHEN** a month is closed
- **THEN** its flights are passed to the rebate engine ordered by `flight_start` and then by flight id

#### Scenario: A closing is all or nothing
- **WHEN** a failure occurs after some rows of a closing were written
- **THEN** none of that closing's rates, snapshots or header remains

#### Scenario: Two concurrent closings of one month do not duplicate
- **WHEN** two requests close the same reviewed month at the same time
- **THEN** each flight ends with exactly one `applied_rates` row and one snapshot, and both requests succeed
- **AND** the month holds one header

#### Scenario: The opening position comes from the frozen rows
- **WHEN** flights are closed after earlier flights of the same counter were frozen
- **THEN** the counter's position before the first new flight is the `position_after` of the latest frozen flight of that counter
- **AND** the frozen flights are not priced again

#### Scenario: Only operations and finance may close
- **WHEN** a user holding neither `operations` nor `finance` requests a closing
- **THEN** the request is rejected as forbidden
- **AND** a request without a valid token is rejected as unauthenticated

#### Scenario: A target flight freezes its revenue and its gross
- **WHEN** the month of the closed Deal flight of the worked example is closed
- **THEN** its `applied_rates` row holds a revenue of 4,400.00 € and a rebate base of 5,500.00 € beside its rebate and platform rate
- **AND** its snapshot holds a revenue of 4,400.00 €, a gross of 5,500.00 €, a rebate of 550.00 €, a platform cost of 1,100.00 €, a margin of 2,750.00 € and the billing basis `reported`

#### Scenario: A month waits for its last day whatever the commitment
- **WHEN** November 2026 holds only committed flights on Adform and the latest succeeded Adform batch covers up to 2026-11-29
- **THEN** closing November is rejected with 409 `month_delivery_not_loaded` naming Adform, and nothing is written
- **AND** once a succeeded Adform batch whose window includes 2026-11-30 exists, the month closes

#### Scenario: A month with a target flight waits for its last day
- **WHEN** November 2026 holds a target flight on Equativ and the latest succeeded Equativ batch covers up to 2026-11-29
- **THEN** closing November is rejected with 409 `month_delivery_not_loaded` and nothing is written
- **AND** once a succeeded Equativ batch whose window includes 2026-11-30 exists, the month closes

#### Scenario: A failed batch or another DSP's batch does not unblock
- **WHEN** the only batches whose window includes 2026-11-30 are a failed Equativ batch and a succeeded Adform batch
- **THEN** closing November is still rejected with 409 `month_delivery_not_loaded`

### Requirement: The counter of a committed flight advances by its billing

The system SHALL price the rebate of a flight whose line is `committed` on its billing (`finance/margin-calculation`), adjusted when an adjustment is in force (`finance/billing-adjustment`), at the rate of its campaign's rebate exception when it has one, and SHALL advance its counter by that billing when it is closed, unless that exception does not count towards the counter (`finance/rebate-exception`). A carry-over billed in the next year advances the counter of that next year, since a flight's counter year is the year of its `flight_start`.

#### Scenario: An under-delivered flight advances its counter by its billing
- **WHEN** a counter stands at 95,000 €, the brackets are 10 % up to 100,000 € and 15 % above, and a closed committed flight contracted for 10,000 € bills 8,000 € because it under-delivered
- **THEN** 5,000 € accrue at 10 % and 3,000 € at 15 %, a rebate of 950 €
- **AND** the counter stands at 103,000 € afterwards

#### Scenario: An adjusted billing advances the counter by the adjusted amount
- **WHEN** a closed committed flight that would bill 3,500.00 € is adjusted to its contracted volume, 5,000.00 €
- **THEN** its rebate is computed on 5,000.00 € and closing its month advances its counter by 5,000.00 €

#### Scenario: A billable carry-over into January accrues on the new year
- **WHEN** a January 2027 flight bills 300.00 € more because of a billable carry-over from its December 2026 flight
- **THEN** those 300.00 € advance the 2027 counter of its group and channel, not the 2026 one

### Requirement: Closing a month freezes the costs and the rebate exception of every flight it covers

The system SHALL store, for every flight a closing freezes, beside the figures of requirement «Closing a month freezes the billing and the rates of every flight it covers»: in its snapshot, its extra cost and its fixed cost, each rounded to two decimals as the margin computed them, with the fixed cost in force of its campaign month it was split from, if any; and in its `applied_rates` row, the extra rate in force of its campaign and the campaign's rebate exception in force, if any, with its mode, its rate and whether it counted towards the counter. A flight priced by an exception SHALL be frozen at step 0, with its position after equal to its position before when the exception does not count. The figures frozen SHALL be those its pending-close read showed. A snapshot and an `applied_rates` row stored before `desk-costs` hold an extra cost, a fixed cost and an extra rate of zero and no exception.

#### Scenario: A closing freezes the costs of a flight
- **WHEN** the month of the committed flight with an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost of 500.00 € is closed
- **THEN** its snapshot holds an extra cost of 350.00 €, a fixed cost of 500.00 €, the fixed cost of its campaign month and a margin of −125.00 €
- **AND** its `applied_rates` row holds an extra rate of 0.50

#### Scenario: A closing freezes the exception of a flight
- **WHEN** the month of a flight priced by a fixed rate of 0.05 that does not count is closed with a counter at 95,000 €
- **THEN** its `applied_rates` row holds step 0, an effective rate of 0.05, the exception with its mode, rate and flag, and a position before and after of 95,000 €

#### Scenario: The pending-close read is what the closing freezes
- **WHEN** a month whose flights carry extra costs, fixed costs and an exception is read as pending close and then closed
- **THEN** every extra cost, fixed cost, rebate, position and margin read after the closing equals the one read before it

#### Scenario: Rows frozen before the costs existed
- **WHEN** a flight frozen before `desk-costs` is read
- **THEN** its extra rate, extra cost and fixed cost are zero and it has no exception

### Requirement: Closing a month freezes the target margin of every flight it covers

The system SHALL store in the `applied_rates` row of every flight a closing freezes, beside the figures of requirement «Closing a month freezes the billing and the rates of every flight it covers», the target margin it was resolved (`finance/target-margin`), its source (`line`, `campaign` or `default`), or none when no level gave one, and whether its campaign was a measurement campaign. The values frozen SHALL be those its pending-close read showed. A closed flight's target check SHALL be read from them and from its snapshot, never from the values in force. A target margin, a threshold or a measurement flag recorded after the closing SHALL change only the flights not frozen. The quality thresholds SHALL NOT be frozen. An `applied_rates` row stored before `desk-alerts` holds no target margin, no source and no measurement flag.

#### Scenario: A closing freezes the target and its source
- **WHEN** the month of a flight whose campaign has a target margin of 35.00 is closed
- **THEN** its `applied_rates` row holds a target margin of 35.00 and the source `campaign`
- **AND** recording 30.00 for the campaign afterwards leaves its target at 35.00

#### Scenario: A closing freezes the measurement flag
- **WHEN** the month of a flight of a measurement campaign is closed and the campaign is later marked as an ordinary campaign
- **THEN** the closed flight's `target_check` is still `measurement_campaign`

#### Scenario: The pending-close read is what the closing freezes
- **WHEN** a month is read as pending close and then closed
- **THEN** every target margin, source and target check read after the closing equals the one read before it

#### Scenario: A flight with no target is frozen without one
- **WHEN** the month of a flight of a `DEMO Channel` line with no line or campaign target margin is closed
- **THEN** its `applied_rates` row holds no target margin and no source, and its `target_check` is `no_target`

#### Scenario: Rows frozen before this change
- **WHEN** a flight frozen before `desk-alerts` is read
- **THEN** its target margin and its source are null, its measurement flag is false and its `target_check` is `no_target`
