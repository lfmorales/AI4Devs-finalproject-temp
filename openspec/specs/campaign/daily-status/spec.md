# campaign/daily-status Specification

## Purpose
The view operations opens every morning: which active campaigns are delivering, how their flights pace against what was contracted, and which ones have stopped — replacing a per-DSP download routine with a page that already knows.

## Requirements

### Requirement: Contracted and delivered volume are shown as distinct quantities

The system SHALL present, for each flight, contracted volume, carry-over, delivery target and delivered volume as separate figures together with the ratio of the delivered volume to the delivery target, and SHALL NOT present a single combined impressions figure. The contracted volume is the flight's, the carry-over is the volume carried to it from the previous flight of its line (`campaign/carryover`, zero when none), the delivery target is the contracted volume plus the carry-over, and the delivered volume is the line's delivery inside the flight's window up to D-1. All four are counted in the delivery metric of the line's channel, OTS for `DOOH` and impressions for every other channel, and the view SHALL label them with that unit, «OTS» or «impresiones». The contracted volume never includes the carry-over.

#### Scenario: Both quantities are visible
- **WHEN** a flight of an active campaign is shown in the daily status
- **THEN** its contracted volume, its carry-over, its delivery target, its delivered volume and the ratio of the delivered volume to the delivery target are all present

#### Scenario: A DOOH flight is shown in OTS
- **WHEN** a DOOH flight with 300,000 contracted OTS and no carry-over has delivered 95,000.75 OTS and 4,800 impressions up to D-1
- **THEN** its contracted volume and its delivery target are shown as 300,000 and its delivered volume as 95,000.75, labelled «OTS»
- **AND** its ratio is 95,000.75 / 300,000

#### Scenario: A CTV flight is shown in impressions
- **WHEN** a CTV flight with 200,000 contracted impressions has delivered 50,000 impressions up to D-1
- **THEN** its contracted and delivered volumes are shown as 200,000 and 50,000 labelled «impresiones»

#### Scenario: A flight with a carry-over shows its delivery target
- **WHEN** a November flight with 500,000 contracted impressions received a carry-over of 100,000 from its October flight and has delivered 190,000 up to D-1
- **THEN** its contracted volume is 500,000, its carry-over 100,000, its delivery target 600,000 and its ratio 190,000 / 600,000

### Requirement: An active campaign missing D-1 delivery is flagged

The system SHALL flag an active campaign whose most recent delivery predates D-1, evaluated after the nightly ingestion has run. For this flag a campaign is active when its status is `active` and D-1 falls within its dates. A delivery row counts as data received whatever its figures, including a row with zero impressions or zero OTS. The flag is not evaluated while D-1 is before the campaign's start; once D-1 is on or after the start, a campaign with no delivery at all is flagged. A campaign that receives rows but stalls is covered by the pacing deviation flag, not by this one: the two flags are distinct.

#### Scenario: A campaign with no delivery for D-1 is flagged
- **WHEN** the nightly ingestion completes and an active campaign's most recent delivery is older than D-1
- **THEN** the campaign is flagged as having received no data

#### Scenario: A campaign delivering through D-1 is not flagged
- **WHEN** an active campaign has delivery dated D-1
- **THEN** it carries no missing-data flag

#### Scenario: A campaign that has not started is not flagged
- **WHEN** a campaign's start date is after D-1
- **THEN** it carries no missing-data flag

#### Scenario: A row with zero impressions counts as data received
- **WHEN** an active campaign's most recent delivery is dated D-1 and has zero impressions
- **THEN** it carries no missing-data flag

#### Scenario: A DOOH row with zero OTS counts as data received
- **WHEN** an active DOOH campaign's most recent delivery is dated D-1 and has 12 impressions and 0.0000 OTS
- **THEN** it carries no missing-data flag

#### Scenario: A campaign with no delivery at all is flagged once D-1 reaches its start
- **WHEN** D-1 is on or after an active campaign's start and the campaign has no delivery
- **THEN** it is flagged as having received no data

#### Scenario: A campaign that has ended is not flagged
- **WHEN** a campaign ended before D-1, even if it was ingested because its dates overlap the window
- **THEN** it carries no missing-data flag

#### Scenario: The flag clears on the next successful ingestion
- **WHEN** a previously flagged campaign receives delivery for the latest day
- **THEN** the flag is no longer raised

### Requirement: Pacing deviation beyond ten percent is flagged

The system SHALL compare, for each flight, delivered volume inside its window against the volume of its delivery target expected by the current date within that window, and SHALL flag a deviation of more than ten percent in either direction for a flight whose line is `committed`. For a flight whose line is `target`, it SHALL flag only a deviation of more than ten percent below the expected volume: delivering more than the target is never flagged, although the pacing still reports the status `over_delivering` and the deviation. The delivery target is the contracted volume plus the carry-over (`campaign/carryover`), whether or not the carry-over is billable. The flag belongs to the flight. Both volumes are counted in the delivery metric of the line's channel; the delivered volume SHALL be compared as an exact decimal, so that OTS decimals decide the ten percent boundary.

#### Scenario: Under-delivery beyond the threshold is flagged
- **WHEN** a flight has delivered more than ten percent below what is expected to date
- **THEN** it is flagged as deviating, together with the days remaining in the flight

#### Scenario: Over-delivery beyond the threshold is flagged
- **WHEN** a flight has delivered more than ten percent above what is expected to date
- **THEN** it is flagged as deviating

#### Scenario: Delivery within the threshold is not flagged
- **WHEN** a flight paces within ten percent of expectation
- **THEN** no deviation flag is raised

#### Scenario: The carry-over raises the expected volume
- **WHEN** a committed flight from 2026-11-01 to 2026-11-30 has 500,000 contracted impressions and a carry-over of 100,000, D-1 is 2026-11-10 and it has delivered 190,000
- **THEN** the expected volume is 600,000 × 10 / 30, which is 200,000, the deviation is −5 % and no deviation flag is raised
- **AND** without the carry-over the expected volume would be 166,666.67, the deviation +14 % and the flight flagged

#### Scenario: A DOOH flight paces on its OTS
- **WHEN** a DOOH flight from 2026-09-01 to 2026-09-30 has 300,000 contracted OTS, D-1 is 2026-09-10 and it has delivered 95,000.75 OTS and 4,800 impressions
- **THEN** the expected volume is 100,000 OTS and the deviation is −4.99925 %
- **AND** no deviation flag is raised, although its impressions are far below 100,000

#### Scenario: Half an OTS crosses the boundary
- **WHEN** the same DOOH flight has delivered exactly 90,000.0000 OTS
- **THEN** the deviation is −10 % and no deviation flag is raised
- **AND** with 89,999.5000 OTS the deviation is −10.0005 % and the flight is flagged, with 20 days remaining

#### Scenario: A DOOH flight with impressions and no OTS is under-delivering
- **WHEN** the same DOOH flight has delivered 4,800 impressions and 0.0000 OTS
- **THEN** its delivered volume is 0 and it is flagged as under-delivering

#### Scenario: A target flight above its target is not flagged
- **WHEN** a `target` flight from 2026-11-01 to 2026-11-30 has a target of 300,000 impressions, D-1 is 2026-11-10 and it has delivered 120,000
- **THEN** the expected volume is 100,000, the deviation is +20 % and the status is `over_delivering`
- **AND** its `pacing_flag` is not raised

#### Scenario: A target flight below its target is flagged
- **WHEN** the same `target` flight has delivered 85,000 impressions
- **THEN** the deviation is −15 % and its `pacing_flag` is raised, with 20 days remaining

#### Scenario: A committed flight above its volume is still flagged
- **WHEN** a `committed` flight with the same figures has delivered 120,000 impressions
- **THEN** its `pacing_flag` is raised

### Requirement: Pacing, the status view and absence are separate responsibilities

The system SHALL calculate pacing for a flight from its contracted volume, its window bounds, a date and the volume delivered inside the window, without regard to whether the flight is shown. Which flights and campaigns the daily status lists is decided by the status view, and delivery that never arrived in a finished flight is surfaced by the absence exception, not by the pacing flag.

#### Scenario: The pacing calculation does not hide a finished flight
- **WHEN** pacing is calculated for a flight that has ended with nothing delivered against a contracted volume
- **THEN** it reports under-delivery

#### Scenario: The status view lists one row per running flight of an active campaign
- **WHEN** the daily status is read
- **THEN** it has one row for each flight whose window contains D-1 and whose campaign has status `active`
- **AND** a flight that has ended is not listed
- **AND** a flight that has not started is not listed
- **AND** a campaign that has not started is not listed

#### Scenario: A line in two months shows only the month in course
- **WHEN** a line has flights in August and September and D-1 falls in September
- **THEN** only the September flight is listed, with its own contracted volume and the delivery inside its window

#### Scenario: The missing-data flag belongs to the campaign and repeats on each row
- **WHEN** a campaign has several rows in the daily status
- **THEN** each carries the campaign's missing-data flag, calculated from the latest delivery of any of its lines

### Requirement: The daily status takes its day from the configured time zone

The system SHALL take D, and from it D-1, for the pacing and the missing-data flag of the daily status from the same time zone as the ingestion, `Europe/Madrid` unless configured otherwise, and not from UTC.

#### Scenario: Just after midnight in Madrid the status already looks at the new day
- **WHEN** the status is read at 00:30 in Madrid on 11 August, which is 22:30 UTC on the 10th
- **THEN** D-1 is 10 August

### Requirement: Cost and margin figures are restricted to operations and finance

The system SHALL withhold cost and margin figures from users who hold neither the `operations` nor the `finance` role, in the API response and not only in the interface.

#### Scenario: A business user sees delivery but not cost
- **WHEN** a user holding `business`, and neither `operations` nor `finance`, reads the daily status
- **THEN** campaigns and their delivery are returned
- **AND** no cost or margin field is present in the response

#### Scenario: Calling the API directly does not bypass the restriction
- **WHEN** a user holding neither `operations` nor `finance` requests a cost or margin resource directly
- **THEN** the request is rejected as forbidden

### Requirement: Loading and empty states are distinguishable

The system SHALL render a list that has not yet loaded differently from a list that loaded and is empty.

#### Scenario: An empty result is not mistaken for a pending one
- **WHEN** the daily status returns no campaigns
- **THEN** the view states that there are none
- **AND** that state is visually distinct from the pending state

### Requirement: The daily status is read through one endpoint for operations, business, finance and trading

The system SHALL expose the daily status at `GET /api/campaign-status` to users holding the `operations`, `business`, `finance` or `trading` role, with one row per flight whose window contains D-1 and whose campaign has status `active`, where D is the day the request is made. Each row SHALL carry the campaign (id and name), the agency (id and name), the line number, the flight (its id, campaign period and window), the contracted volume of the flight (`contracted_impressions`, an integer in the line's delivery metric), the carry-over it received (`carryover`, an integer in the same metric, zero when none), its delivery target (`delivery_target`, the contracted volume plus the carry-over), `delivery_metric` (`impressions` or `ots`), the line's `volume_commitment` (`committed` or `target`), the delivered volume (`delivered`, a decimal string with four decimals, the line's delivery in that metric from the flight's start to D-1), the delivered impressions (`delivered_impressions`, the line's impressions over the same days, whatever the metric), the ratio of the delivered volume to the delivery target, the pacing (expected to date, deviation, days remaining until the flight's last day and the `pacing_flag`) and the `missing_data_flag`. Each row SHALL also carry `measurement_campaign`, whether its campaign is a measurement campaign (`campaign/alert-settings`), `quality_checks`, one check per metric that applies to its line (`campaign/quality-alerts`), each with its `metric` (`ctr`, `viewability` or `vtr`), its `status` (`below_threshold`, `met`, `insufficient_volume` or `no_measurement_data`), its `value_pct` (a decimal string with two decimals, or null), its `threshold_pct`, its `threshold_source` (`line`, `campaign` or `default`) and its `denominator`, and `quality_flag`, raised when any of its checks is `below_threshold`. The sums the checks are computed on SHALL be aggregated in the database like the delivered volume. Pacing SHALL be calculated by the pure pacing function from the delivered volume and the delivery target. The delivered volume and the delivered impressions SHALL be aggregated in the database, without bringing delivery rows into the application. OTS and carry-overs are not cost or margin figures, so they are returned to all four roles; the row SHALL NOT carry whether the carry-over is billable, its reason, or any amount.

#### Scenario: A running flight of an active campaign is listed with its figures
- **WHEN** a user with the `operations`, `business`, `finance` or `trading` role reads the daily status
- **THEN** a flight whose window contains D-1, of an `active` campaign, is listed once
- **AND** its contracted volume, its carry-over, its delivery target and its delivered volume are separate fields
- **AND** the delivered volume counts only the line's delivery from the flight's start to D-1

#### Scenario: A DOOH row carries OTS and impressions separately
- **WHEN** the DOOH flight of 300,000 contracted OTS that delivered 95,000.75 OTS and 4,800 impressions up to D-1 is read
- **THEN** its row carries `contracted_impressions` 300000, `carryover` 0, `delivery_target` 300000, `delivery_metric` `ots`, `delivered` `"95000.7500"` and `delivered_impressions` 4800

#### Scenario: A CTV row carries impressions in both fields
- **WHEN** a CTV flight that delivered 50,000 impressions and 50,000 OTS up to D-1 is read
- **THEN** its row carries `delivery_metric` `impressions`, `delivered` `"50000.0000"` and `delivered_impressions` 50000

#### Scenario: A row with a carry-over
- **WHEN** the November flight with 500,000 contracted impressions and a carry-over of 100,000 is read
- **THEN** its row carries `contracted_impressions` 500000, `carryover` 100000 and `delivery_target` 600000
- **AND** no field says whether the carry-over is billable

#### Scenario: A trading user reads OTS
- **WHEN** a user holding only `trading` reads the daily status of a DOOH flight with a carry-over
- **THEN** its row carries `delivered`, `delivery_metric` `ots`, `carryover` and `delivery_target`
- **AND** no cost, revenue, billing or margin field, no billable flag and no reason is present
- **AND** its quality checks and its measurement flag are present, with no target margin

#### Scenario: A campaign that is not active is not listed
- **WHEN** a campaign has a status other than `active`
- **THEN** none of its flights is listed

#### Scenario: A line with no delivery in a running flight is flagged for pacing
- **WHEN** a running flight has no delivery or only rows of zeros in its delivery metric
- **THEN** it is listed with zero delivered and its `pacing_flag` raised

#### Scenario: Rows with any flag come first
- **WHEN** the daily status is read
- **THEN** rows with a pacing flag, a missing-data flag or a quality flag precede rows with none
- **AND** within each group the rows are ordered by agency name, campaign name and line number

#### Scenario: A row with only a quality warning comes first
- **WHEN** a row paces within ten percent, has D-1 delivery and has a CTR below its threshold
- **THEN** its `quality_flag` is raised and it precedes every row with no flag

#### Scenario: A row carries its quality checks
- **WHEN** the running flight of a display line of `Directo` with 120,000 impressions and 420 clicks is read
- **THEN** its `quality_checks` hold a `ctr` check with `status` `below_threshold`, `value_pct` `"0.35"`, `threshold_pct` `"0.40"`, `threshold_source` `default` and `denominator` 120000, and a `viewability` check
- **AND** its `quality_flag` is raised

#### Scenario: A DOOH row and a measurement campaign carry no checks
- **WHEN** a running `DOOH` flight and a running flight of a measurement campaign are read
- **THEN** both carry empty `quality_checks` and no `quality_flag`
- **AND** the second carries `measurement_campaign` true

#### Scenario: The response carries no cost field
- **WHEN** the daily status is read
- **THEN** no field of the response, however nested, is a cost, revenue, billing or margin figure

#### Scenario: Reading the daily status requires one of the four roles
- **WHEN** a user holding none of the four roles reads the daily status
- **THEN** the request is rejected as forbidden
- **AND** a request without a valid token is rejected as unauthenticated

#### Scenario: A row names the commitment of its line
- **WHEN** the daily status lists a flight of a `target` line and one of a `committed` line
- **THEN** each row carries its line's `volume_commitment`
- **AND** a user holding only `trading` receives it too, because it is not a cost or margin figure

### Requirement: The status screen names a target volume as a target

The system SHALL label the contracted volume of a row whose line is `target` «Objetivo» instead of the label of a committed volume, SHALL show the delivered volume of such a row above its target without any warning, and SHALL show on every row the carry-over labelled «Arrastre» and the delivery target labelled «Objetivo de entrega».

#### Scenario: A target row says Objetivo
- **WHEN** the status screen shows a row of a `target` line that delivered 120,000 impressions against 100,000 expected
- **THEN** its contracted volume is labelled «Objetivo» and no pacing flag is shown

#### Scenario: A row shows its carry-over and its delivery target
- **WHEN** the status screen shows the November flight with a carry-over of 100,000
- **THEN** it shows «Arrastre» 100.000 and «Objetivo de entrega» 600.000, labelled «impresiones»

### Requirement: The status screen shows the quality checks

The system SHALL show on each row of the status screen one label per quality check, naming the metric («CTR», «Visibilidad» or «VTR»), and for a check `below_threshold` or `met` its value and its threshold as percentages with the source of the threshold («línea», «campaña» or «por defecto»); a check `below_threshold` SHALL be shown as a warning. A check `insufficient_volume` SHALL say «volumen insuficiente» with its denominator out of 5,000, and a check `no_measurement_data` SHALL say «sin datos de medición». A row of a measurement campaign SHALL show «Medición». The screen SHALL keep the server's order, in which rows with a quality warning come first, and SHALL compute no ratio and no comparison.

#### Scenario: A low CTR is shown as a warning
- **WHEN** a row has a CTR check `below_threshold` with `value_pct` `"0.35"`, `threshold_pct` `"0.40"` and the source `campaign`
- **THEN** the row shows «CTR 0,35 % < 0,40 % · campaña» as a warning

#### Scenario: A check met is shown without a warning
- **WHEN** a row has a viewability check `met` with `value_pct` `"70.00"`, `threshold_pct` `"65.00"` and the source `default`
- **THEN** the row shows «Visibilidad 70,00 % ≥ 65,00 % · por defecto» and no warning for it

#### Scenario: A check without enough volume says so
- **WHEN** a row has a VTR check `insufficient_volume` with a denominator of 3,200
- **THEN** the row shows «VTR: volumen insuficiente (3.200 de 5.000)»

#### Scenario: Viewability without measurement data says so
- **WHEN** a row of a `Deal` line has a viewability check `no_measurement_data`
- **THEN** the row shows «Visibilidad: sin datos de medición» and no warning for it
