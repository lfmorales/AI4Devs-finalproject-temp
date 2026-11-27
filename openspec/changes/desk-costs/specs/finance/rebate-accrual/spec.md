## MODIFIED Requirements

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

## ADDED Requirements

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
