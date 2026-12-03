## ADDED Requirements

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
