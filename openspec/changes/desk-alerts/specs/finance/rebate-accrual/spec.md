## ADDED Requirements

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
