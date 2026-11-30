## MODIFIED Requirements

### Requirement: An edit of the billing returns the campaign to pending review

The system SHALL record a reopening event of a campaign and month, naming its cause (an adjustment, a carry-over or a carry-over's billable flag), the flight and the user, in the same transaction as the edit, whenever a billing adjustment is written on one of its flights of that month (`finance/billing-adjustment`) or a carry-over or its flag is written on one of them (`campaign/carryover`), and only when the campaign was `reviewed` in that month. It SHALL also record one, naming its cause (a fixed cost, an extra cost or a rebate exception) and the user and no flight, in the same transaction as the edit, whenever a fixed cost of the campaign is written for that month, or an extra cost or a rebate exception of the campaign is written while the campaign has a flight not frozen in that month (`finance/campaign-costs`, `finance/rebate-exception`), each only when the campaign was `reviewed` in that month. An extra cost or an exception may so reopen several months of one campaign at once. No other change reopens a review; in particular, an exception that moves the counter of other campaigns does not reopen theirs.

#### Scenario: An adjustment reopens the review with its cause
- **WHEN** a campaign reviewed in October has one of its October flights adjusted
- **THEN** a reopening event names the adjustment, the flight and the user, and the state is `pending_review`

#### Scenario: An edit of a campaign pending review records nothing
- **WHEN** a campaign pending review in October has one of its October flights adjusted
- **THEN** no reopening event is written and the state is still `pending_review`

#### Scenario: A failed edit does not reopen
- **WHEN** an adjustment of a flight of a reviewed campaign is rejected with 409
- **THEN** no reopening event is written and the state is still `reviewed`

#### Scenario: A fixed cost reopens the review of its month
- **WHEN** a campaign reviewed in October records a fixed cost for October
- **THEN** a reopening event of October names the fixed cost and the user, and no flight, and the state is `pending_review`

#### Scenario: An extra cost reopens every month with a flight not frozen
- **WHEN** a campaign closed in September, reviewed in October and reviewed in November records an extra cost
- **THEN** October and November each get a reopening event naming the extra cost, and both are `pending_review`
- **AND** September gets no event and stays `closed`

#### Scenario: A rebate exception reopens only its own campaign
- **WHEN** a campaign reviewed in October records an exception that counts and moves the counter of another campaign of its group, also reviewed in October
- **THEN** its own October is `pending_review` and the other campaign's October is still `reviewed`

#### Scenario: A refused fixed cost does not reopen
- **WHEN** a fixed cost of a reviewed campaign is rejected with 422 `validation_error`
- **THEN** no reopening event is written and the state is still `reviewed`
