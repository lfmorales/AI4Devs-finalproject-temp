# campaign/quality-alerts Specification

## Purpose
Tells everyone who reads the daily status which running lines deliver below the quality the buyer expects: each running flight's CTR, viewability and VTR, from its start to D-1, against thresholds resolved from its line, its campaign or the default of its format's kind, with no money figure.

## Requirements

### Requirement: The metrics checked depend on the channel and the format's kind

The system SHALL check on a running flight only the metrics that apply to its line:

| Line | CTR | Viewability | VTR |
|---|---|---|---|
| `Directo` or `Deal`, format of kind `display` | yes, display threshold | yes, display threshold | no |
| `Directo` or `Deal`, format of kind `video` | yes, video threshold | yes, video threshold | yes, video threshold |
| `CTV`, any format | no | no | yes, video threshold |
| `DOOH` | no | no | no |
| any other channel | no | no | no |

The kind whose thresholds a line takes (its **threshold kind**) SHALL be `video` for a `CTV` line, whatever its format, and its format's kind for any other line. A flight of a measurement campaign (`campaign/alert-settings`) SHALL have no quality check at all.

#### Scenario: A display line on Directo is checked for CTR and viewability
- **WHEN** the daily status lists a running flight of a `Directo` line whose format is of kind `display`
- **THEN** its checks are CTR and viewability, against the display thresholds

#### Scenario: A video line on Deal is checked for the three metrics
- **WHEN** the daily status lists a running flight of a `Deal` line whose format is of kind `video`
- **THEN** its checks are CTR, viewability and VTR, against the video thresholds

#### Scenario: A CTV line is checked for VTR only, with the video threshold
- **WHEN** the daily status lists a running flight of a `CTV` line whose format is of kind `display`
- **THEN** its only check is VTR, against the video threshold

#### Scenario: A DOOH line is not checked
- **WHEN** the daily status lists a running flight of a `DOOH` line
- **THEN** it has no quality check

#### Scenario: A measurement campaign is not checked
- **WHEN** the daily status lists a running flight of a `Directo` line of a measurement campaign
- **THEN** it has no quality check and carries no quality warning

### Requirement: Every threshold is resolved line first

The system SHALL resolve each threshold of a flight from the first of these levels whose value in force is set (`campaign/alert-settings`): its line's threshold for the metric, its campaign's threshold for the metric and the line's threshold kind, and the default threshold for that kind and metric. A level whose value in force is «Volver al valor heredado» SHALL pass to the next level. The resolved threshold SHALL carry its source: `line`, `campaign` or `default`. A metric that no level gives a threshold is not checked.

#### Scenario: The default of the display kind
- **WHEN** a display line of `Directo` has no line or campaign CTR threshold and the display default is 0.40
- **THEN** its CTR threshold is 0.40 with the source `default`

#### Scenario: The video default is kept apart from the display default
- **WHEN** the display CTR default is 0.40 and the video CTR default is 0.10
- **THEN** a video line of `Deal` with no line or campaign value has a CTR threshold of 0.10

#### Scenario: The campaign's value for the line's kind prevails
- **WHEN** a campaign has a viewability threshold of 70.00 for the video kind and none for the display kind
- **THEN** its video lines have a viewability threshold of 70.00 with the source `campaign`
- **AND** its display lines keep the display default

#### Scenario: The line prevails over the campaign
- **WHEN** one of those video lines has a viewability threshold of 60.00
- **THEN** that line's viewability threshold is 60.00 with the source `line`

### Requirement: Each metric is the ratio of two counts over the flight's window to D-1

The system SHALL compute each metric of a running flight from the sums of its line's stored delivery from the flight's start to D-1, in percentage points:

- CTR: clicks over impressions;
- viewability: viewable impressions over measurable impressions;
- VTR: video completions over impressions.

Each check SHALL have a `status`, the first of these that holds:

1. `no_measurement_data`, for viewability only, when any day of the window holds more viewable impressions than measurable impressions, as the Equativ days stored before the measurable impressions were read do; it prevails over `insufficient_volume` because the measurable impressions of such a day are zero by omission and are not a real volume;
2. `insufficient_volume` when its denominator (impressions for CTR and VTR, measurable impressions for viewability) is below 5,000;
3. `below_threshold` when its value is below its threshold;
4. `met` otherwise.

The `value_pct` of a check SHALL be the exact ratio times 100 truncated to two decimals, and SHALL be null for the first two statuses. The comparison SHALL be exact, in decimal arithmetic: since the threshold has two decimals, a check is `below_threshold` exactly when its `value_pct` is below its threshold. Each check SHALL also carry its denominator. The flight's `quality_flag` SHALL be raised when any of its checks is `below_threshold`.

#### Scenario: A low CTR is flagged
- **WHEN** a display line of `Directo` has 120,000 impressions and 420 clicks from its flight's start to D-1, with a CTR threshold of 0.40
- **THEN** its CTR `value_pct` is "0.35", its status is `below_threshold` and its `quality_flag` is raised

#### Scenario: A value just below the threshold shows below it
- **WHEN** the same line has 479 clicks, a CTR of 0.39916…
- **THEN** its CTR `value_pct` is "0.39" and its status is `below_threshold`
- **AND** with 480 clicks its `value_pct` is "0.40" and its status is `met`

#### Scenario: Viewability is over the measurable impressions
- **WHEN** a display line has 150,000 impressions, 100,000 measurable impressions and 64,999 viewable impressions, with a viewability threshold of 65.00
- **THEN** its viewability `value_pct` is "64.99" and its status is `below_threshold`
- **AND** with 65,000 viewable impressions it is "65.00" and `met`

#### Scenario: VTR on a video line
- **WHEN** a video line has 50,000 impressions and 37,000 video completions, with a VTR threshold of 75.00
- **THEN** its VTR `value_pct` is "74.00" and its status is `below_threshold`

#### Scenario: Fewer than 5,000 in the denominator is not evaluated
- **WHEN** a display line has 4,999 impressions and 2 clicks
- **THEN** its CTR status is `insufficient_volume`, its `value_pct` is null and its denominator is 4,999
- **AND** it raises no `quality_flag`

#### Scenario: Viewability counts its own denominator
- **WHEN** a display line has 10,000 impressions and 4,000 measurable impressions
- **THEN** its CTR is evaluated and its viewability status is `insufficient_volume`

#### Scenario: Equativ days without measurable impressions
- **WHEN** a `Deal` flight's window holds a day stored before the measurable impressions were read, with 3,000 viewable impressions and 0 measurable impressions
- **THEN** its viewability status is `no_measurement_data` and its `value_pct` is null
- **AND** its CTR is still evaluated

#### Scenario: A Deal whose days were all stored before the measurable impressions were read
- **WHEN** a `Deal` flight's window holds three days of 20,000 impressions, 1,000 viewable impressions and 0 measurable impressions each
- **THEN** its viewability status is `no_measurement_data`, its `value_pct` is null and its denominator is 0, although that is below 5,000
- **AND** its CTR is evaluated

#### Scenario: The CTR and the VTR keep their order
- **WHEN** a `Deal` flight whose days were all stored before the measurable impressions were read has 4,000 impressions in its window
- **THEN** its CTR status is `insufficient_volume` with a denominator of 4,000
- **AND** its viewability status is `no_measurement_data`

#### Scenario: Only the flight's window counts
- **WHEN** a line has delivery in October and November and the daily status lists its November flight
- **THEN** its metrics count only the delivery from the November flight's start to D-1

### Requirement: Quality checks carry no money figure

The system SHALL return a flight's quality checks, its threshold sources, its `quality_flag` and its campaign's measurement flag to every role that reads the daily status, `operations`, `business`, `finance` and `trading`, and SHALL NOT add to them any cost, revenue, billing, rebate, margin or target margin figure.

#### Scenario: Trading reads the quality checks
- **WHEN** a user holding only `trading` reads the daily status of a flight with a CTR below its threshold
- **THEN** its row carries the CTR check with its value, its threshold, its source and its status
- **AND** no money field and no target margin is present
