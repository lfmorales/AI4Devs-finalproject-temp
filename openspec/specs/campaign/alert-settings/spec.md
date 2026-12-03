# campaign/alert-settings Specification

## Purpose
Lets Operations set, and Finance read, the values the control desk's warnings are computed from: the target margins and the quality thresholds at the default, campaign and line levels, and the measurement flag of a campaign, each edit kept with its author and its moment.

## Requirements

### Requirement: The initial defaults are data inserted by the migration

The system SHALL hold one default target margin per channel family and one default threshold per format kind and metric, and SHALL insert these initial values with the migration that creates them, with no author:

| Default target margin | Value |
|---|---|
| Display (`Directo` and `Deal`) | 40.00 % |
| `DOOH` | 25.00 % |
| `CTV` | 25.00 % |

| Default threshold | Display (`Directo` and `Deal`) | Video |
|---|---|---|
| CTR | 0.40 % | 0.10 % |
| Viewability | 65.00 % | 65.00 % |
| VTR (completed views) | not evaluated | 75.00 % |

The display and the video thresholds SHALL be stored apart, so that each can be changed without the other. A `CTV` line takes the video thresholds (`campaign/quality-alerts`). The defaults SHALL NOT depend on the rows of the channel or format catalogues, so that a database whose masters are loaded after the migration has them.

#### Scenario: A new database has the eight defaults
- **WHEN** the migrations run on an empty database and the defaults are read
- **THEN** the target margins are 40.00 for display, 25.00 for DOOH and 25.00 for CTV
- **AND** the thresholds are CTR 0.40 and viewability 65.00 for display, and CTR 0.10, viewability 65.00 and VTR 75.00 for video
- **AND** none of them has an author

#### Scenario: There is no display VTR
- **WHEN** a default VTR threshold for the display kind is posted
- **THEN** it is rejected with 422 `validation_error` and nothing is written

### Requirement: Every value is only added and the latest is in force

The system SHALL store every default, campaign and line target margin, every default, campaign and line threshold and every measurement flag as a new row with its author and its moment, SHALL never update or delete one, and SHALL take as in force the row with the highest id of its key: the channel family for a default target margin; the campaign, or the line, for a target margin; the format kind and the metric for a default threshold; the campaign, the format kind and the metric for a campaign threshold; the line and the metric for a line threshold; the campaign for a measurement flag. The database SHALL refuse an update or a delete of any of their rows. A campaign or line key SHALL accept «Volver al valor heredado», stored as a row without a value, which returns its key to the next level; a default SHALL always have a value. Every percentage SHALL be in percentage points with at most two decimals, from 0 to 100. None of these values carries validity dates; none moves an amount, so recording one SHALL NOT reopen the monthly review of any campaign or wait for the closing of a month.

#### Scenario: A second value replaces the first
- **WHEN** a campaign records a target margin of 35.00 and later one of 32.00
- **THEN** its target margin in force is 32.00 and both rows are kept in its history

#### Scenario: The database refuses an edit
- **WHEN** an update or a delete is attempted on a row of any of the three tables
- **THEN** the database refuses it

#### Scenario: Recording a value does not reopen the review
- **WHEN** a reviewed campaign records a target margin, a threshold or its measurement flag
- **THEN** its review state is unchanged and no review event is written

### Requirement: Operations records the defaults

The system SHALL expose, restricted to the `operations` role, `POST /targets/defaults/target-margins` taking `channel_family` (`display`, `dooh` or `ctv`) and `target_margin_pct`, and `POST /targets/defaults/quality-thresholds` taking `format_kind` (`display` or `video`), `metric` (`ctr`, `viewability` or `vtr`) and `threshold_pct`. Each SHALL store the row with the user who made the request and the moment, and SHALL answer 201 with it and the author's name. The system SHALL reject the request, writing nothing, with 422 `validation_error` when the family, the kind or the metric is unknown, the combination is `display` with `vtr`, or the percentage is missing, null, below 0, above 100, has more than two decimals or is a JSON number.

#### Scenario: Operations changes the video CTR without touching the display one
- **WHEN** a user holding `operations` records a video CTR default of 0.15
- **THEN** the response is 201 with the kind, the metric, 0.15, the author, the author's name and the moment
- **AND** the video CTR default in force is 0.15 and the display CTR default is still 0.40

#### Scenario: An invalid default is refused
- **WHEN** a default target margin is posted for the family `digital`, with 101.00, with 40.005, with null or with the JSON number 40
- **THEN** each is rejected with 422 `validation_error` and nothing is written

### Requirement: Operations records the values of a campaign and of its lines

The system SHALL expose, restricted to the `operations` role:

- `POST /targets/campaigns/{campaign_id}/target-margins` taking `campaign_line_id` (null for the campaign) and `target_margin_pct` (null for «Volver al valor heredado»);
- `POST /targets/campaigns/{campaign_id}/quality-thresholds` taking `campaign_line_id` (null for the campaign), `format_kind` (required for the campaign, refused for a line), `metric` and `threshold_pct` (null for «Volver al valor heredado»);
- `POST /targets/campaigns/{campaign_id}/measurement` taking `measurement` (true or false).

Each SHALL store the row with the user who made the request and the moment, and SHALL answer 201 with it and the author's name. A value recorded after a month is closed SHALL change only the flights not frozen (`finance/rebate-accrual`). The system SHALL reject the request, writing nothing, with:

- 404 `campaign_not_found` when the campaign does not exist;
- 404 `campaign_line_not_found` when the line does not belong to the campaign;
- 422 `metric_not_evaluated` when a line threshold names a metric that does not apply to that line (`campaign/quality-alerts`);
- 422 `validation_error` when the kind or the metric is unknown, the combination is `display` with `vtr`, a campaign threshold has no `format_kind`, a line threshold has one, `measurement` is not a boolean, or the percentage is below 0, above 100, has more than two decimals or is a JSON number.

#### Scenario: Operations sets a campaign's target margin
- **WHEN** a user holding `operations` records a target margin of 35.00 for a campaign
- **THEN** the response is 201 with the campaign, no line, 35.00, the author, the author's name and the moment
- **AND** every line of the campaign without a line value takes 35.00 with the source `campaign`

#### Scenario: Operations sets a line's threshold
- **WHEN** operations records a viewability threshold of 60.00 for a video line of `Deal` of the campaign
- **THEN** the response is 201 and that line's viewability threshold is 60.00 with the source `line`

#### Scenario: A line value goes back to the inherited value
- **WHEN** operations records a null viewability threshold for the same line
- **THEN** the line takes its campaign's value for the video kind, or the video default

#### Scenario: A metric that does not apply to the line is refused
- **WHEN** operations records a CTR threshold for a `CTV` line, or any threshold for a `DOOH` line
- **THEN** the response is 422 `metric_not_evaluated` and nothing is written

#### Scenario: A line of another campaign is refused
- **WHEN** operations records a target margin naming a line of another campaign
- **THEN** the response is 404 `campaign_line_not_found` and nothing is written

#### Scenario: Operations marks a measurement campaign
- **WHEN** operations records `measurement` true for a campaign
- **THEN** the response is 201 and the campaign is a measurement campaign from the next read
- **AND** recording `measurement` false later makes it an ordinary campaign again

### Requirement: The values are read with their history

The system SHALL expose, to the `operations` and `finance` roles, `GET /targets/defaults`, which SHALL return each default target margin and each default threshold with its value in force and its history, and `GET /targets/campaigns/{campaign_id}`, which SHALL return the campaign's target margin, its thresholds per kind and metric and its measurement flag, and for each of its lines its target margin and its thresholds per applying metric, each with its value in force (or none), its history and, for a line, the resolved value with its source. Every history SHALL be ordered latest first, each row with its value (or «Volver al valor heredado»), its author's name and its moment, a default inserted by the migration having no author. `GET /targets/campaigns/{campaign_id}` SHALL answer 404 `campaign_not_found` for a campaign that does not exist. Neither route writes anything.

#### Scenario: Finance reads a campaign's values
- **WHEN** a user holding only `finance` reads the values of a campaign with a campaign target margin of 35.00 and a line threshold
- **THEN** the response is 200 with the campaign's target margin in force, its history and the line's threshold with its resolved value and source

#### Scenario: A campaign with no values of its own
- **WHEN** a campaign has recorded no value
- **THEN** each of its lines shows the resolved defaults with the source `default` and empty histories

### Requirement: The defaults screen shows and records the defaults

The system SHALL offer a screen «Objetivos y umbrales», reachable from the navigation by users holding `operations` or `finance`, which SHALL show the default target margin of each family and the default thresholds of each kind and metric, each with its history by name, and SHALL offer the forms that record them only to users holding `operations`. Rejections SHALL be shown in Spanish. The screen SHALL compute no figure.

#### Scenario: Operations changes a default on the screen
- **WHEN** a user holding `operations` changes the video VTR default to 70 % on «Objetivos y umbrales»
- **THEN** the screen shows 70 % in force and the previous 75 % in its history with the author's name

#### Scenario: Finance reads the screen without forms
- **WHEN** a user holding only `finance` opens «Objetivos y umbrales»
- **THEN** it shows every default and its history and offers no form

### Requirement: The campaign dialog shows and records the values of a campaign and its lines

The system SHALL offer a dialog «Objetivos y avisos de la campaña», opened from each campaign on the margin screen and from a campaign selector on «Objetivos y umbrales» that lists every campaign, whether or not any of its flights has started, so that its values can be set before it is launched. The dialog SHALL show the campaign's target margin, its thresholds per kind and metric and its measurement flag, and for each line its target margin and the thresholds of the metrics that apply to it, each with its resolved value, its source («Línea», «Campaña» or «Por defecto») and its history by name. It SHALL offer the forms, including «Volver al valor heredado» and the measurement flag, only to users holding `operations`, and SHALL stay open while the margin is read again after a value is recorded.

#### Scenario: Operations sets a line's target margin from the dialog
- **WHEN** a user holding `operations` sets 30 % as the target margin of line 2 in the dialog
- **THEN** line 2 shows 30 % with the source «Línea» and the margin screen reads its flights against 30 %

#### Scenario: A campaign that has not started is set before its launch
- **WHEN** a user holding `operations` chooses on «Objetivos y umbrales» a campaign whose flights all start next month, which the margin screen does not list yet
- **THEN** the dialog opens with its lines and their resolved defaults
- **AND** a CTR threshold recorded for one of its lines is the one its first running flight is checked against on the daily status

#### Scenario: Finance reads the dialog without forms
- **WHEN** a user holding only `finance` opens the dialog
- **THEN** it shows every value, source and history and offers no form

### Requirement: A measurement campaign is labelled everywhere it is listed

The system SHALL label a measurement campaign «Medición» on the daily status, for its four roles, and on the margin screen. The label SHALL carry no money figure.

#### Scenario: Trading sees a measurement campaign labelled
- **WHEN** a user holding only `trading` reads the daily status of a measurement campaign
- **THEN** its rows show «Medición» and no quality warning
