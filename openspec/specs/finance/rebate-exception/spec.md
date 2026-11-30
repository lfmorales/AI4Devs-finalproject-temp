# finance/rebate-exception Specification

## Purpose
Lets Operations take a campaign out of its group's rebate scale, with no rebate or with a fixed rate and a reason, and decide whether its billing still adds to the annual rebate counter it accrues on (its group's, or its agency's when the agency has a scale of its own), so that a campaign negotiated apart is priced and accrued as it was negotiated.

## Requirements

### Requirement: A campaign can carry a rebate exception

The system SHALL expose `POST /margin/campaigns/{campaign_id}/rebate-exceptions`, restricted to the `operations` role, taking `mode`, `reason` (mandatory, not blank) and, depending on the mode, `rate` and `counts_towards_counter`. The modes SHALL be:

- `none` («Sin extraprima»): the campaign's flights have no rebate; `counts_towards_counter` is mandatory and `rate` is not given;
- `fixed_rate` («Tasa fija»): the campaign's flights have a rebate of `rate`, a decimal string between 0 and 1 with at most six decimals (0.05 is 5 %), on their rebate base; `counts_towards_counter` is mandatory;
- `schedule` («Según escala»): the campaign returns to the ladder of `finance/rebate-schedule`; neither `rate` nor `counts_towards_counter` is given.

The system SHALL store the campaign, the mode, the rate, the flag, the reason, the user who made the request and the moment, and SHALL answer 201 with them and the author's name. The exception in force of a campaign is its latest one (`finance/campaign-costs`, requirement «The costs are only added and the latest is in force»); a campaign with none, or whose latest is `schedule`, has no exception in force. The system SHALL reject the request, writing nothing, with 404 `campaign_not_found` when the campaign does not exist and 422 `validation_error` when the mode is unknown, the reason is missing or blank, `rate` is missing with `fixed_rate` or given with another mode, `counts_towards_counter` is missing with `none` or `fixed_rate` or given with `schedule`, or the rate is below 0, above 1, has more than six decimals or is a JSON number.

#### Scenario: Operations exempts a campaign from the rebate
- **WHEN** a user holding `operations` records the mode `none`, `counts_towards_counter` true and the reason «Campaña institucional sin extraprima pactada» for a campaign
- **THEN** the response is 201 with the mode, the flag, the reason, the author, the author's name and the moment
- **AND** it is the exception in force of the campaign

#### Scenario: Operations gives a campaign a fixed rate
- **WHEN** a user holding `operations` records the mode `fixed_rate` with a rate of 0.05, `counts_towards_counter` false and a reason
- **THEN** the response is 201 and the campaign's flights not frozen are priced at 5 %

#### Scenario: A campaign returns to the scale
- **WHEN** a campaign with an exception in force records the mode `schedule` with a reason
- **THEN** it has no exception in force and its flights not frozen are priced by the ladder again

#### Scenario: An invalid exception is refused
- **WHEN** an exception is posted with the mode `fixed_rate` and no rate, with the mode `none` and a rate, with the mode `none` and no `counts_towards_counter`, with the mode `schedule` and `counts_towards_counter`, with a rate of 1.5, with a rate of 0.1234567, with the JSON number 0.05 or with a blank reason
- **THEN** each is rejected with 422 `validation_error` and nothing is written

### Requirement: An exempted flight is priced by its campaign's exception

The system SHALL price the rebate of a flight whose campaign has an exception in force, while the flight is not frozen, with that exception instead of the ladder: zero with the mode `none`, and its rebate base (its billing when its line is `committed`, its served gross when its line is `target`, to date while it runs; `finance/rebate-accrual`) times the rate with the mode `fixed_rate`, unrounded and rounded once by the margin. No bracket is charged. The rebate SHALL be recorded at step 0 of the ladder (`finance/rebate-schedule`), with no schedule, no source year and no zero reason, and its effective rate is the exception's rate, or zero with `none`. The flight's rates SHALL report the exception's mode, rate and flag.

#### Scenario: A committed flight at a fixed rate
- **WHEN** a closed committed flight that bills 8,000.00 € belongs to a campaign with a fixed rate of 0.05
- **THEN** its rebate is 400.00 €, recorded at step 0 with an effective rate of 0.05

#### Scenario: A flight without rebate
- **WHEN** the same flight belongs to a campaign whose exception is `none`
- **THEN** its rebate is 0.00 €, at step 0, with no zero reason

#### Scenario: A target flight at a fixed rate is priced on its gross
- **WHEN** the closed Deal flight with a gross of 5,500.00 € and a reported revenue of 4,400.00 € belongs to a campaign with a fixed rate of 0.08
- **THEN** its rebate is 440.00 €

#### Scenario: A running flight at a fixed rate
- **WHEN** a running committed flight has billed 450.00 € to date and its campaign has a fixed rate of 0.05
- **THEN** its rebate is 22.50 €, not pro-rated, and it is provisional

### Requirement: The exception decides whether the campaign's billing adds to the counter

The system SHALL keep an exempted flight on the counter it would accrue on without the exception (its group's for its channel and the year of its `flight_start`, or its agency's when an agency schedule would price it; `finance/rebate-accrual`). When `counts_towards_counter` is true, closing the flight SHALL advance that counter by its rebate base, as any other flight; when it is false, the counter SHALL NOT move: the flight's position after is its position before. In either case the flight does not take the rate of the counter's brackets, and the flights that follow it on the counter are priced from the position it leaves. A running exempted flight never advances the counter, as any running flight.

#### Scenario: A campaign whose billing adds to the counter
- **WHEN** a counter stands at 95,000 €, its brackets are 10 % up to 100,000 € and 15 % above, a closed flight that bills 8,000.00 € belongs to a campaign with a fixed rate of 0.05 that counts, and a later closed flight of another campaign on the same counter bills 2,000.00 €
- **THEN** the first flight's rebate is 400.00 € and the counter stands at 103,000 € after it
- **AND** the later flight accrues entirely at 15 %, a rebate of 300.00 €

#### Scenario: A campaign whose billing does not add to the counter
- **WHEN** the same flights are closed with the exception set not to count
- **THEN** the first flight's rebate is 400.00 €, its position before and after are both 95,000 €
- **AND** the later flight accrues entirely at 10 %, a rebate of 200.00 €, and the counter stands at 97,000 € after it

#### Scenario: No rebate and still on the counter
- **WHEN** the first flight's campaign has the exception `none` and counts
- **THEN** its rebate is 0.00 € and the counter stands at 103,000 € after it

#### Scenario: No rebate and off the counter
- **WHEN** the first flight's campaign has the exception `none` and does not count
- **THEN** its rebate is 0.00 € and the counter stays at 95,000 €

#### Scenario: A target flight that counts advances its Deal counter by its gross
- **WHEN** the closed Deal flight with a gross of 5,500.00 € belongs to a campaign with a fixed rate that counts
- **THEN** its `Deal` counter advances by 5,500.00 €

### Requirement: A rebate exception changes only the flights not frozen

The system SHALL apply the exception in force to the flights of its campaign that are not frozen, whatever their month, and SHALL NOT change a frozen flight's rebate, its counter position or any total because of a later exception (`finance/campaign-costs`, requirement «A cost edited after a closing does not move a closed flight»). A closed flight keeps the exception, or the absence of one, its closing froze (`finance/rebate-accrual`).

#### Scenario: An exception recorded after a closing
- **WHEN** a campaign's October flights were closed by the ladder at 10 % and the campaign records a fixed rate of 0.05 in November
- **THEN** its October flights keep their rebate, their step and their positions
- **AND** its November flights, not frozen, are priced at 5 % at step 0
