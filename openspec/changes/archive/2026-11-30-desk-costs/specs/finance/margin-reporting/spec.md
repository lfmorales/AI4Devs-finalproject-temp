## ADDED Requirements

### Requirement: Every level carries the extra cost and the fixed cost

The system SHALL return, in `GET /margin`, `extra_cost` and `fixed_cost` on every flight, as decimal strings with two decimals (`finance/campaign-costs`), and on every line, campaign and the totals as the exact sums of those of their flights. A flight's `rates` SHALL carry `extra_rate`, the extra rate it was priced with (the frozen one for a closed flight), and `rebate_exception`, the campaign exception it was priced with, with its `mode`, its `rate` and its `counts_towards_counter`, or null when the ladder priced it (`finance/rebate-exception`); its `rebate_step` is then 0. A flight's `rates.effective_rebate_rate` SHALL be a decimal string with six decimals, as the other rates of the response, whether the flight is running, pending close or closed. A closed flight's `delivery_change` SHALL carry `extra_cost_difference`. The fixed cost reaches the margin of the month filtered: a read of October carries October's fixed cost and no other month's.

#### Scenario: The worked flight reports its costs
- **WHEN** the committed flight with an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost of 500.00 € is read
- **THEN** it carries `extra_cost` `"350.00"`, `fixed_cost` `"500.00"`, `margin` `"-125.00"` and `rates.extra_rate` `"0.500000"`
- **AND** its line, its campaign and the totals add both

#### Scenario: A flight without costs carries zeros
- **WHEN** a flight of a campaign with no extra cost and no fixed cost is read
- **THEN** it carries `extra_cost` `"0.00"`, `fixed_cost` `"0.00"`, `rates.extra_rate` `"0.000000"` and `rates.rebate_exception` null

#### Scenario: An exempted flight reports its exception
- **WHEN** a flight of a campaign with a fixed rate of 0.05 that does not count is read
- **THEN** its `rates.rebate_step` is 0 and its `rates.rebate_exception` carries `mode` `fixed_rate`, `rate` `"0.050000"` and `counts_towards_counter` false

#### Scenario: The effective rebate rate has six decimals in every state
- **WHEN** a running flight, a flight pending close and a closed flight, each priced at 10 %, are read
- **THEN** each carries `rates.effective_rebate_rate` `"0.100000"`

#### Scenario: A campaign's fixed cost appears whole in its month
- **WHEN** October 2026 of a campaign whose three October flights have started and share a fixed cost of 1,000.00 € is read with the filter of October
- **THEN** the campaign carries `fixed_cost` `"1000.00"`

### Requirement: The margin screen shows and records the costs of a campaign

The system SHALL show on the margin screen, at every level, «Coste extra» and «Coste fijo» beside «Coste de plataforma», and on a flight priced by an exception, beside its rebate, «Sin extraprima» or «Tasa fija» with its rate as a percentage («Tasa fija 5 %», with a no-break space before the sign), followed by «, no suma al contador» when it does not count («Tasa fija 5 %, no suma al contador»). Each campaign SHALL offer «Costes de la campaña», showing the fixed cost of each month, the extra rate and the rebate exception in force, each with its history, its concept or reason, its author by name and its moment. To a user holding `operations` it SHALL offer the three forms, each with its concept or reason required: the fixed cost of a month, the extra rate, and the exception with «Según escala», «Sin extraprima» and «Tasa fija» and, for the last two, «Suma al contador anual de extraprima». The form of the extra cost SHALL carry the help text «Solo para costes que el DSP no incluye en su propio coste, como una activación de audiencia que se paga aparte. El coste de Adform ya incluye su comisión y los costes de datos de Equativ se muestran aparte: no los repitas aquí.». A user holding `finance` SHALL see the dialog without the forms. A refusal SHALL be shown with a message in Spanish, «El mes ya está cerrado: su coste fijo no se puede cambiar.» for 409 `month_closed`. No screen computes an amount, a split or a rebate.

#### Scenario: An exempted flight names its exception beside its rebate
- **WHEN** a flight of a campaign with a fixed rate of 0.05 that does not count is shown
- **THEN** its rebate is followed by «Tasa fija 5 %, no suma al contador»

#### Scenario: Operations records a fixed cost from the screen
- **WHEN** a user holding `operations` records a fixed cost of 1,000.00 € for October with a concept in «Costes de la campaña»
- **THEN** the dialog shows it in force with the user's name and the moment, and the margin read again shows the campaign's «Coste fijo» of October
- **AND** the dialog and the campaign stay open while the margin is read again, so the next cost is recorded without opening them again

#### Scenario: Finance reads the costs without changing them
- **WHEN** a user holding `finance` opens «Costes de la campaña»
- **THEN** the costs, the exception and their histories are shown and no form is offered

#### Scenario: The extra cost form explains what it is for
- **WHEN** a user holding `operations` opens the form of the extra cost
- **THEN** it shows the help text that the extra cost is only for costs the DSP does not include in its own cost

#### Scenario: A closed month refuses the fixed cost with its reason
- **WHEN** a fixed cost is recorded from the screen for a month that holds a closing header
- **THEN** the screen shows «El mes ya está cerrado: su coste fijo no se puede cambiar.» and nothing changes
