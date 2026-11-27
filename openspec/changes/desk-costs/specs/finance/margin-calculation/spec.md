## MODIFIED Requirements

### Requirement: The flight is the unit of calculation

The system SHALL compute revenue, media cost, rebate, platform cost, extra cost, fixed cost and margin per flight, SHALL define the margin of a line as the sum of the margins of its flights, and SHALL define the margin of a campaign as the sum of the margins of its lines. A cost that belongs to a campaign rather than to a flight reaches the flights first: the extra cost of a flight is its campaign's extra rate on its own delivered impressions, and its fixed cost is its part of the fixed cost of its campaign month (`finance/campaign-costs`), so that the line and the campaign add them like any other amount.

#### Scenario: A line is the sum of its flights
- **WHEN** a line has three flights with margins of 100.00 €, 250.50 € and -40.25 €
- **THEN** the margin of the line is 310.25 €

#### Scenario: A campaign is the sum of its lines
- **WHEN** a campaign has two lines with margins of 310.25 € and 89.75 €
- **THEN** the margin of the campaign is 400.00 €

#### Scenario: A flight never crosses a year
- **WHEN** a line runs from 2026-12-15 to 2027-01-20
- **THEN** it has two flights, one ending on 2026-12-31 and one starting on 2027-01-01
- **AND** no flight spans two calendar months, and so none spans two years

#### Scenario: A campaign's fixed cost reaches its total whole
- **WHEN** a campaign's fixed cost of 1,000.00 € for October 2026 is split into 500.00 €, 300.00 € and 200.00 € between the October flights of its three lines, all started
- **THEN** each line carries the part of its flight, the campaign's fixed cost for October is 1,000.00 €
- **AND** the campaign's margin is still the sum of the margins of its lines

### Requirement: The margin includes the platform cost

The system SHALL compute the margin of a flight as revenue less media cost, less agency rebate, less platform cost, less extra cost, less fixed cost, each already rounded, and SHALL express the margin percentage as margin over revenue. The platform cost SHALL be computed on the delivered impressions for every channel, including a channel whose delivery metric is OTS. The platform cost of a closed flight is the one its closing froze, on the delivered impressions of that moment and the platform rate frozen with it. The extra cost and the fixed cost are those of `finance/campaign-costs`; a flight of a campaign without them carries 0.00 € of each, so that its margin is revenue less media cost, less rebate, less platform cost, as before them.

#### Scenario: All four terms are applied
- **WHEN** a closed flight has revenue of 3,631.01 €, a media cost of 1,200.00 €, a rebate of 907.75 €, a platform cost of 700.00 € and no extra cost or fixed cost
- **THEN** the margin is 823.26 €
- **AND** the margin percentage is that margin over revenue, 22.7 %
- **AND** the media cost of 1,200.00 € in this example is a placeholder, since real cost only exists in Adform

#### Scenario: The rebate is a percentage of the sale price
- **WHEN** the agency rebate of a `committed` flight is computed
- **THEN** its base is the flight's revenue, not media cost and not delivered volume
- **AND** the base of a `target` flight is its served gross, not its reported revenue

#### Scenario: The platform cost is computed on the delivered volume of the window
- **WHEN** the platform cost of a flight is computed
- **THEN** it is the line's delivered impressions between `flight_start` and `flight_end`, divided by 1000, times the platform rate in force
- **AND** 700,000 delivered impressions at 1.00 € per thousand give 700.00 €

#### Scenario: A DOOH flight pays the platform on impressions, not on OTS
- **WHEN** the closed DOOH flight above, with 280,000.50 delivered OTS and 12,000 delivered impressions, is calculated with a platform rate of 1.00 € per thousand
- **THEN** its platform cost is 12.00 €, not 280.00 €
- **AND** closing its month freezes the same platform rate and gives the same platform cost

#### Scenario: Every platform type uses the same model
- **WHEN** a `Deal` flight and a `Directo` flight with the same commitment and the same figures are calculated
- **THEN** they have the same margin
- **AND** the same terms apply to both, and no rule reads the channel

#### Scenario: A restatement after closing does not change a closed flight's platform cost
- **WHEN** a flight closed with 700,000 delivered impressions at 1.00 € per thousand has 1,200,000 impressions in its window after a restatement
- **THEN** its platform cost is still 700.00 €

#### Scenario: The extra cost and the fixed cost are subtracted
- **WHEN** a closed committed flight has revenue of 3,500.00 €, a media cost of 1,200.00 €, a rebate of 875.00 €, a platform cost of 700.00 € on 700,000 impressions, an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost of 500.00 €
- **THEN** the margin is −125.00 € and the margin percentage "-3.57"
- **AND** the flight is flagged `below_cost`

### Requirement: Every amount is rounded to two decimals, half up, before subtracting

The system SHALL round the revenue, media cost, rebate, platform cost and extra cost of each flight to 2 decimals, half up, before they are subtracted, SHALL take as its fixed cost its part of its campaign month's fixed cost, which is already whole cents (`finance/campaign-costs`), SHALL compute the margin of the flight from the rounded amounts, and SHALL compute every line or campaign total as the exact sum of the amounts of its flights.

#### Scenario: The rebate is rounded before the margin
- **WHEN** the rebate of a flight is 25 % of a revenue of 3,631.01 €, which is 907.7525 €
- **THEN** the rebate is 907.75 €
- **AND** the margin is computed from 907.75 €

#### Scenario: A half rounds up
- **WHEN** an amount is exactly 2.525 €
- **THEN** it is rounded to 2.53 €

#### Scenario: A total equals the sum of its detail
- **WHEN** the amounts of the flights of a line are rounded and then added
- **THEN** the line total equals that sum exactly, with no further rounding

#### Scenario: The extra cost is rounded once
- **WHEN** a flight has 12,345 delivered impressions and its campaign's extra rate is 0.50 € per thousand, which is 6.1725 €
- **THEN** its extra cost is 6.17 €
- **AND** the margin is computed from 6.17 €

### Requirement: A flight with a negative margin is flagged

The system SHALL flag as `below_cost`, labelled "Margen negativo", a flight whose final margin is below zero, that is revenue less media cost, less rebate, less platform cost, less extra cost, less fixed cost, each amount rounded before it is subtracted. It SHALL report on its line and its campaign how many of their flights are flagged, and SHALL NOT alter any total because of the flag.

#### Scenario: A negative final margin is surfaced
- **WHEN** a flight's revenue less media cost, rebate, platform cost, extra cost and fixed cost, each rounded, is below zero
- **THEN** the flight is flagged `below_cost`
- **AND** its line and its campaign count it
- **AND** it still contributes its true value to every total

#### Scenario: A media cost above revenue is not the test
- **WHEN** a flight's media cost is below its revenue but the rebate and the platform cost take the final margin below zero
- **THEN** the flight is flagged `below_cost`

#### Scenario: A media cost above revenue is always flagged
- **WHEN** a flight's media cost exceeds its revenue
- **THEN** its final margin is negative, because the rebate, the platform cost, the extra cost and the fixed cost are never negative
- **AND** the flight is flagged `below_cost`

#### Scenario: A margin of exactly zero is not flagged
- **WHEN** a flight's final margin is 0.00
- **THEN** it is not flagged

#### Scenario: A fixed cost can take a flight below zero
- **WHEN** a flight with a margin of 375.00 € before its fixed cost carries a fixed cost of 500.00 €
- **THEN** its margin is −125.00 € and it is flagged `below_cost`

### Requirement: A line without a price has no revenue and no rebate

The system SHALL accept a line whose sale CPM is 0.00 when its contracted impressions are above zero and SHALL never accept a negative CPM. For such a flight whose line is `committed`, revenue SHALL be 0, the rebate SHALL be 0 and the margin SHALL be minus the sum of the media cost, the platform cost, the extra cost and the fixed cost, and a fixed cost reaches it only when every flight of its campaign month is without a price (`finance/campaign-costs`). For such a flight whose line is `target`, the gross and the rebate SHALL be 0 and the revenue SHALL still be the reported revenue. Flights, the split of the volume and the pacing do not change, because the volume is still positive. The flight, its line and its campaign SHALL carry `zero_sale`, labelled "Sin venta", and every total SHALL count how many flights are `zero_sale`.

#### Scenario: A line without a price still has cost
- **WHEN** a flight with contracted impressions above zero, a CPM of 0.00, a media cost of 120.00 €, a platform cost of 30.00 € and no extra cost or fixed cost is calculated
- **THEN** revenue is 0.00 € and the rebate is 0.00 €
- **AND** the margin is -150.00 €
- **AND** the flight is `zero_sale` and `below_cost`

#### Scenario: Zero sale reaches the line and the campaign
- **WHEN** a campaign has one line without a price and one with a price
- **THEN** the flight and the line without a price carry `zero_sale`, and so does the campaign
- **AND** each total counts one `zero_sale` flight

#### Scenario: Zero sale advances no counter
- **WHEN** a flight has `zero_sale`
- **THEN** its revenue adds 0 to its rebate counter

#### Scenario: A target line without a price keeps its reported revenue
- **WHEN** a closed `target` flight with a CPM of 0.00 served 10,000 impressions and its DSP reports a revenue of 40.00 €, with a platform rate of 1.00 €
- **THEN** its gross and its rebate are 0.00 €, its revenue is 40.00 € and its margin is 30.00 €
- **AND** it carries `zero_sale`

### Requirement: A closed flight is checked against its current delivery

The system SHALL compare every closed flight with the delivery stored now inside its window, and SHALL flag it `delivery_changed` when its current margin differs from its frozen margin by 1.00 € or more, in either direction, or when its current delivered volume differs from its frozen delivered volume by 1 % or more of the frozen volume; a frozen delivered volume of zero is exceeded by any current volume that is not zero. The check SHALL change no amount, no volume, no flag and no total of the flight or of any level above it.

The check SHALL report, each as the current value less the frozen one: the difference of the delivered volume (four decimals), of the delivered impressions (an integer), of the media cost and of the extra cost (both rounded to two decimals before subtracting); for a `target` flight only, of the reported revenue and of the buyer's spend (both rounded to two decimals before subtracting); and, for a `committed` flight closed with this change, of the billable volume (four decimals) and of the billing (two decimals). It SHALL also report the current margin and its difference from the frozen margin. The current margin is the frozen margin's formula with only the delivery changed:

- the revenue is the current billing for a `committed` flight closed with this change: its billable volume recomputed on the current delivered volume with the cap frozen in its snapshot (its contracted volume, plus its carry-over when the carry-over was billable), at the frozen sale CPM, rounded; with a frozen billing basis of `contracted` it is the billing of the frozen cap, with `delivered` the current delivered volume's, and with `custom` the frozen revenue;
- the revenue is the frozen one for a `committed` flight closed before this change, and the current reported revenue, rounded, for a `target` flight;
- the media cost is the current one, rounded; the rebate is the frozen one; the platform cost is the current delivered impressions divided by 1000 times the frozen platform rate, rounded; the extra cost is the current delivered impressions divided by 1000 times the frozen extra rate, rounded; the fixed cost is the frozen one; and the margin is revenue less media cost, less rebate, less platform cost, less extra cost, less fixed cost. A snapshot stored before `desk-costs` has an extra rate and a fixed cost of zero.

No rebate, rate, rebate exception, adjustment, carry-over, fixed cost, extra rate or master is resolved again for it. A flight that is not closed is not checked.

#### Scenario: The restated committed flight of the example is flagged
- **WHEN** the committed flight of 1,000,000 contracted impressions at 5.00 € closed with 700,000 delivered impressions, a revenue of 3,500.00 €, a media cost of 1,200.00 €, a rebate of 875.00 € (25 %), a platform cost of 700.00 € at 1.00 € and a margin of 725.00 € now has 1,200,000 delivered impressions and a media cost of 3,000.00 € in its window
- **THEN** its current billable volume is 1,000,000, its current billing 5,000.00 €, and its current margin 5,000.00 − 3,000.00 − 875.00 − 1,200.00, which is −75.00 €, a difference of −800.00 €
- **AND** its delivered impressions differ by 500,000, its billable volume by 300,000, its billing by 1,500.00 € and its media cost by 1,800.00 €, and it is flagged `delivery_changed`
- **AND** its revenue is still 3,500.00 € and its margin still 725.00 €

#### Scenario: A flight closed before this change keeps comparing with its frozen revenue
- **WHEN** a committed flight closed before this change with a revenue of 5,000.00 €, a media cost of 1,200.00 €, a rebate of 1,250.00 €, a platform cost of 700.00 € on 700,000 impressions at 1.00 € and a margin of 1,850.00 € now has 1,200,000 delivered impressions and a media cost of 3,000.00 €
- **THEN** its current margin is 5,000.00 − 3,000.00 − 1,250.00 − 1,200.00, which is −450.00 €, a difference of −2,300.00 €
- **AND** its billable volume and billing differences are null
- **AND** with its stored delivery equal to the one it was closed with, it is not flagged

#### Scenario: A custom billing does not move with the delivery
- **WHEN** a committed flight closed with a custom billing of 4,200.00 € has more delivered impressions in its window afterwards
- **THEN** its current billing is 4,200.00 € and its billing difference is 0.00

#### Scenario: A delivery equal to the frozen one raises nothing
- **WHEN** a closed flight's stored delivery is the one it was closed with
- **THEN** every difference is zero, its current margin equals its margin, and it is not flagged

#### Scenario: A margin difference of 1.00 € is flagged and 0.99 € is not
- **WHEN** a closed flight's current delivery differs from the frozen one only in its media cost, by 0.99 €
- **THEN** it is not flagged
- **AND** with a media cost changed by 1.00 € it is flagged

#### Scenario: A delivered volume 1 % away is flagged
- **WHEN** a closed DOOH flight with 300,000 contracted OTS, frozen with 300,000.0000 delivered OTS, now has 303,000.0000 OTS, so that its billing stays at its cap and its current margin differs by less than 1.00 €
- **THEN** it is flagged `delivery_changed`
- **AND** with 302,999.9999 OTS it is not

#### Scenario: Delivery appearing after a closing with none is flagged
- **WHEN** a flight was closed with no delivery and 10 impressions are stored in its window afterwards
- **THEN** it is flagged `delivery_changed`

#### Scenario: A restated target flight keeps the closing's rebate in its current margin
- **WHEN** the closed Deal flight of the worked example (revenue 4,400.00 €, gross 5,500.00 €, rebate 550.00 €, platform cost 1,100.00 € on 1,100,000 impressions at 1.00 €, margin 2,750.00 €) now has 1,300,000 served impressions, a reported revenue of 5,200.00 € and a buyer's spend of 6,500.00 € in its window
- **THEN** its current margin is 5,200.00 − 0.00 − 550.00 − 1,300.00, which is 3,350.00 €, a difference of 600.00 €
- **AND** its reported revenue differs by 800.00 € and its buyer's spend by 1,000.00 €, and its billable volume and billing differences are null
- **AND** it is flagged `delivery_changed`, and its revenue, gross, rebate and margin are still 4,400.00 €, 5,500.00 €, 550.00 € and 2,750.00 €

#### Scenario: A committed flight reports no revenue or spend difference
- **WHEN** a committed closed flight is checked
- **THEN** its reported revenue and buyer's spend differences are absent

#### Scenario: A running or pending-close flight is not checked
- **WHEN** a running flight or a flight pending close is read
- **THEN** it is not flagged `delivery_changed` and carries no check

#### Scenario: The extra cost follows the delivery and the fixed cost does not
- **WHEN** the committed flight of the restated example was closed with an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost of 500.00 €, so a margin of −125.00 €, and now has 1,200,000 delivered impressions and a media cost of 3,000.00 € in its window
- **THEN** its current margin is 5,000.00 − 3,000.00 − 875.00 − 1,200.00 − 600.00 − 500.00, which is −1,175.00 €, a difference of −1,050.00 €
- **AND** its extra cost differs by 250.00 €, and it is flagged `delivery_changed`
- **AND** its extra cost is still 350.00 €, its fixed cost 500.00 € and its margin −125.00 €

#### Scenario: A cost edited after the closing is not a change of delivery
- **WHEN** a closed flight's delivery is the one it was closed with and its campaign's extra rate is changed afterwards
- **THEN** its current margin equals its margin and it is not flagged `delivery_changed`

## ADDED Requirements

### Requirement: A closed flight reads its extra cost and its fixed cost from its snapshot

The system SHALL take the extra cost and the fixed cost of a closed flight from the snapshot its closing stored (`finance/rebate-accrual`), and SHALL NOT compute either again from the stored delivery, the extra rates, the fixed costs or the split of its campaign month. A snapshot stored before `desk-costs` holds an extra cost and a fixed cost of 0.00 €, which were the costs of its flight when it was closed.

#### Scenario: A closed flight keeps its costs whatever is recorded later
- **WHEN** a flight closed with an extra cost of 350.00 € and a fixed cost of 500.00 € is read after its window was restated, its campaign's extra rate changed and a flight of its campaign month was registered after the closing
- **THEN** it still carries an extra cost of 350.00 €, a fixed cost of 500.00 € and the margin it was closed with

#### Scenario: A flight closed before the costs existed carries none
- **WHEN** a flight closed before `desk-costs` is read
- **THEN** its extra cost and its fixed cost are 0.00 € and its margin is the one it was closed with
