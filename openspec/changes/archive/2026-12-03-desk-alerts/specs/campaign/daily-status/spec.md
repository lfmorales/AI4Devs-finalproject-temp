## MODIFIED Requirements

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

## ADDED Requirements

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
