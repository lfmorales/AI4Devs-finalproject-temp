# finance/campaign-costs Specification

## Purpose
Lets Operations charge a campaign the two costs the control desk keeps outside the DSPs: a fixed cost per calendar month and an extra cost per thousand delivered impressions, each with its concept, its author and its moment, so that the margin of a campaign, of its lines and of its flights includes them and its closing freezes them.

## Requirements

### Requirement: A campaign month can carry a fixed cost

The system SHALL expose `POST /margin/campaigns/{campaign_id}/fixed-costs`, restricted to the `operations` role, taking `year`, `month`, `amount` (a decimal string with at most two decimals, zero or above) and `concept` (mandatory, not blank), which SHALL store the campaign, the month, the amount, the concept, the user who made the request and the moment, and SHALL answer 201 with them and the author's name. The fixed cost in force of a campaign month is its latest one (requirement «The costs are only added and the latest is in force»); an amount of zero removes it. The fixed cost is charged whole to the margin of that month as soon as it is recorded, whatever the campaign delivered: it is never pro-rated by delivery or by elapsed days.

The system SHALL reject the request, writing nothing, with:

- 404 `campaign_not_found` when the campaign does not exist;
- 404 `campaign_month_not_found` when the campaign has no flight in that month;
- 409 `month_closed` when the month holds a closing header (`finance/rebate-accrual`);
- 422 `validation_error` when the year or the month is invalid, the concept is missing or blank, or the amount is missing, negative, has more than two decimals or is a JSON number.

#### Scenario: Operations records the fixed cost of a month
- **WHEN** a user holding `operations` records a fixed cost of 1,000.00 € with the concept «Producción de creatividades» for October 2026 of a campaign with October flights
- **THEN** the response is 201 with the campaign, October 2026, the amount, the concept, the author, the author's name and the moment
- **AND** it is the fixed cost in force of that campaign month

#### Scenario: A second fixed cost of the month replaces the first
- **WHEN** the same campaign month later records a fixed cost of 1,200.00 € with another concept
- **THEN** its fixed cost in force is 1,200.00 €, not 2,200.00 €, and the first row is kept in its history

#### Scenario: A fixed cost of zero removes it
- **WHEN** the same campaign month records a fixed cost of 0.00 € with the concept «Anulado: lo paga el cliente»
- **THEN** its fixed cost in force is 0.00 € and no flight of the month carries any part of it

#### Scenario: A month without flights of the campaign is not found
- **WHEN** a fixed cost is recorded for a month in which the campaign has no flight
- **THEN** the response is 404 `campaign_month_not_found` and nothing is written

#### Scenario: A closed month refuses a fixed cost
- **WHEN** a fixed cost is recorded for a month that holds a closing header
- **THEN** the response is 409 `month_closed` and nothing is written

#### Scenario: An invalid fixed cost is refused
- **WHEN** a fixed cost is posted with a blank concept, with an amount of −1.00, with an amount of 10.005 or with the JSON number 100
- **THEN** each is rejected with 422 `validation_error` and nothing is written

### Requirement: The fixed cost is split between the started flights of its month

The system SHALL split the fixed cost in force of a campaign month between the campaign's flights of that month that have started by `as_of`, in proportion to the contracted revenue of each flight (its contracted volume / 1000 × its line's sale CPM). The parts SHALL be whole cents adding up exactly to the fixed cost: each flight takes the floor of its exact share in cents, and the cents left go one by one to the flights with the largest remainder, the earliest `flight_start` first and then the lowest flight id on a tie. When every flight sharing it has a contracted revenue of zero, the split SHALL be in equal parts with the same rule for the remainder. A flight whose line has a sale CPM of 0 takes no part when another flight of the month has a contracted revenue above zero. The part of a flight is its `fixed_cost`. A campaign month none of whose flights has started has no flight that carries it and SHALL appear in no figure. A flight that has not started carries no part. Since its parts add up exactly, the campaign's total for the month carries the whole fixed cost once every flight of it has started.

The split SHALL be recomputed on every read while the month is not closed, so that a flight that starts takes its part from that day on. The parts are frozen with the first closing of the month. A flight not frozen in a month that holds a closing header (a flight registered after the month was closed) SHALL take no part of the fixed cost, before and after a later closing freezes it, and the parts of the flights frozen before it do not change.

#### Scenario: The fixed cost is split by contracted revenue
- **WHEN** a campaign has three October 2026 flights, all started, on lines of 1,000,000 impressions at 5.00 € (5,000.00 €), 300,000 OTS at 10.00 € (3,000.00 €) and 500,000 impressions at 4.00 € (2,000.00 €), and a fixed cost of 1,000.00 € for October
- **THEN** their fixed costs are 500.00 €, 300.00 € and 200.00 €
- **AND** the campaign's fixed cost for October is 1,000.00 €

#### Scenario: The cent left goes to the largest remainder
- **WHEN** the same three flights share a fixed cost of 100.01 €
- **THEN** their fixed costs are 50.01 €, 30.00 € and 20.00 €

#### Scenario: Equal remainders give the cent to the earliest flight
- **WHEN** three flights with a contracted revenue of 1,000.00 € each, starting on 2026-10-01, 2026-10-01 and 2026-10-05, the first two with ids 7 and 4, share a fixed cost of 100.00 €
- **THEN** the flight with id 4 carries 33.34 € and the other two 33.33 € each

#### Scenario: Only the flights that have started share it
- **WHEN** the third flight of the first scenario starts on 2026-10-15 and `as_of` is 2026-10-10
- **THEN** the first two flights carry 625.00 € and 375.00 € and the third carries none
- **AND** with `as_of` 2026-10-20 they carry 500.00 €, 300.00 € and 200.00 €

#### Scenario: A month whose flights have not started shows nothing yet
- **WHEN** a campaign has a fixed cost of 1,000.00 € for December 2026 and none of its December flights has started by `as_of`
- **THEN** no flight, line, campaign or total carries any part of it

#### Scenario: Flights without a price share it in equal parts
- **WHEN** the three flights of a campaign month all have a sale CPM of 0.00 € and share a fixed cost of 90.00 €
- **THEN** each carries 30.00 €

#### Scenario: A flight without a price takes no part beside a priced one
- **WHEN** a campaign month has a flight at 5.00 € and a flight at 0.00 €, both started, and a fixed cost of 300.00 €
- **THEN** the priced flight carries 300.00 € and the other 0.00 €

#### Scenario: A flight registered after the closing takes no part
- **WHEN** October 2026 was closed with the three flights of the first scenario carrying 500.00 €, 300.00 € and 200.00 €, a fourth line of the campaign is registered afterwards with an October flight, and a second closing freezes it
- **THEN** the fourth flight carries a fixed cost of 0.00 €, before and after its closing
- **AND** the first three still carry 500.00 €, 300.00 € and 200.00 €

### Requirement: A campaign can carry an extra cost per thousand delivered impressions

The system SHALL expose `POST /margin/campaigns/{campaign_id}/extra-costs`, restricted to the `operations` role, taking `rate_per_thousand` (a decimal string in euros per thousand delivered impressions with at most six decimals, zero or above) and `concept` (mandatory, not blank), which SHALL store the campaign, the rate, the concept, the user who made the request and the moment, and SHALL answer 201 with them and the author's name. The extra rate in force of a campaign is its latest one, and applies to every line of the campaign; a rate of zero removes it. The extra cost is only for a cost that the DSP does not include in its own cost: the media cost of Adform already includes its fees, and the data costs that Equativ reports are flagged and never subtracted (`finance/margin-calculation`), so an extra cost SHALL NOT be used to repeat either. The system SHALL reject the request, writing nothing, with 404 `campaign_not_found` when the campaign does not exist and 422 `validation_error` when the concept is missing or blank or the rate is missing, negative, has more than six decimals or is a JSON number.

#### Scenario: Operations records an extra cost
- **WHEN** a user holding `operations` records an extra rate of 0.50 € per thousand with the concept «Activación de audiencia de terceros» for a campaign
- **THEN** the response is 201 with the campaign, the rate, the concept, the author, the author's name and the moment
- **AND** it is the extra rate in force of every line of that campaign

#### Scenario: A rate of zero removes it
- **WHEN** the same campaign later records a rate of 0.00 € with the concept «Ya no se activa la audiencia»
- **THEN** its flights not frozen carry an extra cost of 0.00 €

#### Scenario: An invalid extra cost is refused
- **WHEN** an extra cost is posted for a campaign that does not exist, with a blank concept, with a rate of −0.10, with a rate of 0.1234567 or with the JSON number 0.5
- **THEN** the first is rejected with 404 `campaign_not_found`, the others with 422 `validation_error`, and nothing is written

### Requirement: The extra cost of a flight is on its delivered impressions

The system SHALL compute the extra cost of a flight that has started and is not frozen as its line's delivered impressions inside its window, up to `as_of`, divided by 1000, times the extra rate in force of its campaign, rounded once to two decimals, half up, like the platform cost. It SHALL be computed on the delivered impressions for every channel, never on OTS, and SHALL NOT be pro-rated. A flight of a campaign without an extra rate carries an extra cost of 0.00 €.

#### Scenario: The extra cost of a committed flight
- **WHEN** a flight with 700,000 delivered impressions in its window belongs to a campaign with an extra rate of 0.50 € per thousand
- **THEN** its extra cost is 350.00 €

#### Scenario: A DOOH flight pays the extra cost on impressions, not on OTS
- **WHEN** a DOOH flight with 280,000.50 delivered OTS and 12,000 delivered impressions belongs to the same campaign
- **THEN** its extra cost is 6.00 €, not 140.00 €

#### Scenario: A running flight pays it on its delivery to date
- **WHEN** a running flight has delivered 90,000 impressions by `as_of` and its campaign's extra rate is 0.50 € per thousand
- **THEN** its extra cost is 45.00 € and it is provisional

### Requirement: The costs are only added and the latest is in force

The system SHALL store every fixed cost, every extra cost and every rebate exception (`finance/rebate-exception`) as a new row with its author and its moment, SHALL never update or delete one, and SHALL take as in force the row with the highest id of its key: the campaign and the month for a fixed cost, the campaign for an extra cost and for an exception. The database SHALL refuse an update or a delete of any of their rows. None of them carries validity dates: a closed month is protected by its snapshot (requirement «A cost edited after a closing does not move a closed flight»).

#### Scenario: The database refuses to change a cost
- **WHEN** an update or a delete of a fixed cost, an extra cost or a rebate exception row is attempted in the database
- **THEN** it is refused

#### Scenario: Two rows of one key keep both
- **WHEN** an extra rate of 0.50 € and then one of 0.30 € are recorded for a campaign
- **THEN** both rows exist and 0.30 € is the one in force

### Requirement: The costs of a campaign are read with their history

The system SHALL expose `GET /margin/campaigns/{campaign_id}/costs`, restricted to the `operations` and `finance` roles, returning, for the campaign, the fixed cost in force of each month that has one with its history, the extra rate in force with its history, and the rebate exception in force with its history (`finance/rebate-exception`), each row with its value, its concept or reason, its author, its author's name and its moment, latest first, and SHALL answer 404 `campaign_not_found` when the campaign does not exist. Amounts and rates are decimal strings. Reading writes nothing.

#### Scenario: The costs of a campaign and their history
- **WHEN** a campaign has two fixed costs recorded for October, one for November, two extra rates and one exception
- **THEN** the response carries October with its latest amount and both rows, November with its row, the latest extra rate with both rows and the exception with its row, each with its author's name and its moment

#### Scenario: A campaign without costs
- **WHEN** a campaign with no fixed cost, no extra cost and no exception is read
- **THEN** it carries no month, no extra rate in force and no exception in force, with empty histories

### Requirement: A cost edited after a closing does not move a closed flight

The system SHALL freeze, when a flight is closed, its extra cost and its part of the fixed cost (`finance/rebate-accrual`), and SHALL NOT let a later fixed cost, extra cost or rebate exception change a frozen flight, its line, its campaign or any total. An extra cost or a rebate exception recorded after a closing SHALL apply only to the flights of the campaign that are not frozen.

#### Scenario: A new extra rate leaves a closed month as it was
- **WHEN** October 2026 is closed with a flight carrying an extra cost of 350.00 € at 0.50 € per thousand and the campaign's extra rate is changed to 1.00 € afterwards
- **THEN** the October flight still carries 350.00 € and its margin is unchanged
- **AND** the campaign's November flight, not frozen, is priced at 1.00 € per thousand

### Requirement: The costs keep AdOps360's names

The system SHALL name the margin's terms in its screens, its API and its documentation with AdOps360's names, and SHALL map the names of the campaign engine of the control desk (`motor-campanas`) to them as follows, so that a figure of the desk is read as the figure it is:

| Campaign engine | AdOps360 (API) | AdOps360 (screen) |
|---|---|---|
| `ObjetivoMes.coste_fijo` | `fixed_cost`, the fixed cost of a campaign month, charged whole (the engine pro-rates it by delivery) | «Coste fijo» |
| `ConfigCampana.coste_extra_cpm`, `extra` | `extra_rate` and `extra_cost` | «Coste extra» |
| `ConfigCampana.rebate_pct` | the fixed rate of a campaign's rebate exception, `rebate_exception` | «Excepción de extraprima» |
| `AjustesGenerales.extraprima_por_grupo` | the rebate schedule of a holding group (`finance/rebate-schedule`) | «Rebate» |
| `coste_interno_cpm`, `interno` («coste interno») | `platform_rate` and `platform_cost` | «Coste de plataforma» |
| `coste_plataforma` («coste de plataforma», the DSP's cost with its fee) | `media_cost` | «Coste de medios» |
| `bruto` | `revenue` of a committed flight, its billing | «Facturable» |
| `margen` | `margin`, after every cost, the platform cost included | «Margen» |
| `margen_pct` over `bruto` | `margin_pct` over `revenue` | «% de margen» |

AdOps360's `gross_revenue` («Bruto») is only a target flight's served gross and is not the engine's `bruto`.

#### Scenario: The engine's internal cost is the platform cost
- **WHEN** the desk reads a campaign with a `coste_interno_cpm` of 1.00 and AdOps360 reads the same campaign
- **THEN** the figure AdOps360 shows for it is the platform cost, at the platform rate, and no field or label of AdOps360 is named «coste interno»

#### Scenario: The engine's platform cost is the media cost
- **WHEN** the desk's `coste_plataforma` of a campaign is compared with AdOps360
- **THEN** it is compared with the media cost, not with the platform cost
