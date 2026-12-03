# finance/target-margin Specification

## Purpose
Tells Operations and Finance which flights, lines and campaigns earn less than the margin they are expected to earn: each flight carries a target margin resolved from its line, its campaign or the default of its channel's family, and is checked against its total margin while it runs and once it is closed.

## Requirements

### Requirement: Every flight has a target margin resolved line first

The system SHALL give every flight a target margin, in percentage points with two decimals, resolved from the first of these levels whose value in force is set (`campaign/alert-settings`): its line's target margin, its campaign's target margin, and the default target margin of its channel's family. The families SHALL be `display` for the channels `Directo` and `Deal`, `dooh` for `DOOH` and `ctv` for `CTV`; a channel with any other name has no family and no default. A level whose value in force is «Volver al valor heredado» SHALL pass to the next level. The resolved target SHALL carry its source: `line`, `campaign` or `default`. A flight that no level gives a value has no target margin.

#### Scenario: A Directo flight takes the default of the display family
- **WHEN** a `Directo` flight's line and campaign have no target margin and the `display` default is 40.00
- **THEN** its target margin is 40.00 with the source `default`

#### Scenario: DOOH and CTV take their own defaults
- **WHEN** a `DOOH` flight and a `CTV` flight have no line or campaign target margin and both defaults are 25.00
- **THEN** each has a target margin of 25.00 with the source `default`

#### Scenario: The campaign prevails over the default
- **WHEN** a `Deal` flight's campaign has a target margin of 35.00 and its line has none
- **THEN** its target margin is 35.00 with the source `campaign`

#### Scenario: The line prevails over the campaign
- **WHEN** the same flight's line has a target margin of 30.00
- **THEN** its target margin is 30.00 with the source `line`

#### Scenario: A line set back to the inherited value takes the campaign's
- **WHEN** the same line later records «Volver al valor heredado»
- **THEN** its target margin is 35.00 with the source `campaign` again

#### Scenario: A demonstration channel has no default
- **WHEN** a flight of the channel `DEMO Channel` has no line or campaign target margin
- **THEN** it has no target margin

### Requirement: A flight's total margin is checked against its target

The system SHALL check every flight that has started against its target margin and SHALL give it one `target_check`, the first of these that holds:

1. `measurement_campaign` when its campaign is a measurement campaign (`campaign/alert-settings`);
2. `no_target` when it has no target margin;
3. `no_revenue` when its revenue is 0.00 or below;
4. `insufficient_volume` when its delivered volume, in the delivery metric of its line's channel (OTS for `DOOH`, impressions for every other channel), is below 5,000;
5. `below_target` when its `margin_pct` (`finance/margin-calculation`) is below its target margin;
6. `on_target` otherwise.

The margin compared SHALL be the total margin, revenue less media cost, rebate, platform cost, extra cost and fixed cost, as a percentage of revenue, with the two decimals, half up, that the margin shows; a `margin_pct` equal to the target is not below it. A running flight SHALL be checked on its billable margin to date and its check is provisional, like its margin; a flight that has ended and is not closed SHALL be checked on its pending-close margin; a closed flight SHALL be checked on the margin of its snapshot against the target, the source and the measurement flag frozen with it (`finance/rebate-accrual`). The check SHALL never change any amount, flag or total.

#### Scenario: A running flight below its target is flagged
- **WHEN** a running `Directo` flight with a target of 40.00 has a revenue to date of 10,000.00 €, a margin of 3,800.00 € and 120,000 delivered impressions
- **THEN** its `margin_pct` is "38.00" and its `target_check` is `below_target`
- **AND** the check is provisional

#### Scenario: A flight on its target is not flagged
- **WHEN** the same flight has a margin of 4,000.00 €
- **THEN** its `target_check` is `on_target`

#### Scenario: The shown percentage is compared, not the exact ratio
- **WHEN** the same flight has a margin of 3,999.60 €, which is 39.996 % of its revenue
- **THEN** its `margin_pct` is "40.00" and its `target_check` is `on_target`

#### Scenario: The platform cost is part of the margin compared
- **WHEN** a flight with a revenue of 10,000.00 € has a margin of 4,100.00 € before a platform cost of 300.00 € and a target of 40.00
- **THEN** its margin is 3,800.00 €, its `margin_pct` is "38.00" and its `target_check` is `below_target`

#### Scenario: Fewer than 5,000 delivered is not evaluated
- **WHEN** a running flight has delivered 4,999 impressions and a margin far below its target
- **THEN** its `target_check` is `insufficient_volume`
- **AND** with 5,000 delivered impressions it is evaluated

#### Scenario: A DOOH flight counts its OTS
- **WHEN** a `DOOH` flight has delivered 6,000.0000 OTS and 1,200 impressions
- **THEN** its delivered volume is 6,000 and it is evaluated

#### Scenario: A flight without revenue is not evaluated
- **WHEN** a flight of a line with a sale CPM of 0.00 has a revenue of 0.00 €
- **THEN** its `target_check` is `no_revenue` and it is still flagged «Margen negativo» when its margin is below zero

#### Scenario: A flight with a negative revenue is not evaluated
- **WHEN** a running `Deal` flight with a target of 40.00 has a reported revenue of −100.00 € and a margin of −500.00 €, which over that revenue would read "500.00"
- **THEN** its `target_check` is `no_revenue`
- **AND** it is still flagged «Margen negativo»

#### Scenario: A measurement campaign carries no margin warning
- **WHEN** a flight of a measurement campaign has a margin far below its target
- **THEN** its `target_check` is `measurement_campaign`
- **AND** its revenue, costs and margin are reported as for any other flight

#### Scenario: A flight closed before this change has no target
- **WHEN** a flight closed before this change is read
- **THEN** its target margin and its source are null and its `target_check` is `no_target`

### Requirement: A line, a campaign and the totals are checked against the target of their flights weighted by revenue

The system SHALL take as **evaluated** the flights of a level whose `target_check` is `on_target` or `below_target`, and SHALL give each line, campaign and the totals:

- `target_margin_pct`: the sum over its evaluated flights of revenue × target margin, divided by the sum of their revenue, two decimals, half up;
- `evaluated_margin_pct`: the sum of the margin of its evaluated flights over the sum of their revenue, in percentage points, two decimals, half up;
- `target_check`: `below_target` when `evaluated_margin_pct` is below `target_margin_pct`, `on_target` when it is not, and `not_evaluated` when the level has no evaluated flight, in which case both percentages are null;
- `below_target_count` and `target_evaluated_count`: how many of its flights are `below_target` and evaluated.
- `target_check_provisional`: true when any of its evaluated flights' check is provisional, false when none is and when the level is `not_evaluated`.

Every sum SHALL be exact before the final rounding. A level with a single evaluated flight SHALL have that flight's target and check. The flights of a measurement campaign are never evaluated, so they add nothing to the weighted target or to the counts of the levels above them. A flight that has not started has no `target_check` and is never evaluated.

#### Scenario: A campaign mixing two channels weighs their targets by revenue
- **WHEN** a campaign has a `Directo` flight with a revenue of 6,000.00 €, a margin of 2,500.00 € and a target of 40.00, and a `CTV` flight with a revenue of 4,000.00 €, a margin of 900.00 € and a target of 25.00, both evaluated
- **THEN** the campaign's `target_margin_pct` is "34.00" and its `evaluated_margin_pct` is "34.00"
- **AND** its `target_check` is `on_target`, its `below_target_count` is 1 and its `target_evaluated_count` is 2

#### Scenario: The weighted check can fall below
- **WHEN** the `CTV` flight of the same campaign has a margin of 800.00 €
- **THEN** the campaign's `evaluated_margin_pct` is "33.00" and its `target_check` is `below_target`

#### Scenario: A flight not evaluated weighs nothing
- **WHEN** a line has an evaluated flight with a revenue of 5,000.00 €, a margin of 2,100.00 € and a target of 40.00, and a flight with `insufficient_volume`
- **THEN** the line's `target_margin_pct` is "40.00", its `evaluated_margin_pct` is "42.00" and its `target_evaluated_count` is 1

#### Scenario: A level with nothing evaluated
- **WHEN** every flight of a campaign is `no_revenue` or `insufficient_volume`
- **THEN** its `target_check` is `not_evaluated` and its `target_margin_pct` and `evaluated_margin_pct` are null

#### Scenario: A flight that has not started weighs nothing
- **WHEN** a line has an evaluated flight with a revenue of 5,000.00 €, a margin of 2,100.00 € and a target of 40.00, and a flight that has not started
- **THEN** the line's `target_margin_pct` is "40.00", its `evaluated_margin_pct` is "42.00" and its `target_evaluated_count` is 1

#### Scenario: A running flight that is not evaluated does not make the check provisional
- **WHEN** a line has an ended flight that is evaluated and a running flight with `insufficient_volume`
- **THEN** the line's `target_check_provisional` is false

#### Scenario: A running flight that is evaluated makes the check provisional
- **WHEN** the running flight of the same line is evaluated
- **THEN** the line's `target_check_provisional` is true, and so are those of its campaign and of the totals

#### Scenario: A measurement campaign stays out of the totals' target
- **WHEN** the period holds the campaign of the first scenario and a measurement campaign
- **THEN** the totals' `target_margin_pct`, `evaluated_margin_pct`, `below_target_count` and `target_evaluated_count` are those of the first campaign alone
- **AND** the totals' revenue and margin still include the measurement campaign

### Requirement: The target margin is restricted to operations and finance

The system SHALL return the target margin, its source, its check, the weighted target, the evaluated margin and the margin before the platform cost only to users holding `operations` or `finance`, in the API response and not only in the interface. A user holding `business` or `trading`, and neither of the other two, SHALL receive none of them on any route.

#### Scenario: Trading never sees a target margin
- **WHEN** a user holding only `trading` reads the daily status of a flight below its target
- **THEN** no target margin, source, check or margin before the platform cost is present in the response

#### Scenario: Finance reads the target margin
- **WHEN** a user holding only `finance` reads the margin
- **THEN** each flight carries its target margin, its source and its check
