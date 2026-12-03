# identity/access-matrix Specification

## Purpose
Fixes which roles each existing route accepts and keeps money figures away from the roles that must not see them, enforced at the endpoint and never only in the interface.

## Requirements

### Requirement: Each route accepts only the roles of the access matrix

The system SHALL accept on each existing route the roles below and no others.

| Routes | Roles |
|---|---|
| Reads of campaigns and of the masters | operations, business, finance |
| Writes of campaigns and of the masters | operations |
| Delivery status | operations, business, finance, trading |
| Ingestion exceptions, DSP mappings, DSP catalogue, flight preview, unmapped lines | operations |
| `GET /margin` and `POST /margin/closings` | operations, finance |
| `GET /margin/campaigns/{campaign_id}/costs` | operations, finance |
| `POST /margin/campaigns/{campaign_id}/fixed-costs`, `POST /margin/campaigns/{campaign_id}/extra-costs` and `POST /margin/campaigns/{campaign_id}/rebate-exceptions` | operations |
| `POST /margin/rebate-schedules` and `POST /margin/platform-rates` | operations |
| `GET /targets/defaults` and `GET /targets/campaigns/{campaign_id}` | operations, finance |
| `POST /targets/defaults/target-margins`, `POST /targets/defaults/quality-thresholds`, `POST /targets/campaigns/{campaign_id}/target-margins`, `POST /targets/campaigns/{campaign_id}/quality-thresholds` and `POST /targets/campaigns/{campaign_id}/measurement` | operations |
| `GET /billing`, `POST /billing/flights/{flight_id}/adjustments`, `GET /billing/flights/{flight_id}/adjustments`, `POST /billing/reviews`, `POST /billing/reviews/withdrawals`, `PUT /billing/flights/{flight_id}/carryover/billable` and `GET /billing/export` | operations, finance |
| `PUT /flights/{flight_id}/carryover` | operations, trading |
| `POST /users/activation` | operations |
| `GET /users/me` | operations, business, finance, trading |

A response to a user holding `trading` SHALL carry no cost, revenue, billing, rebate or margin amount, no billing adjustment or its reason, and no billable flag of a carry-over, whatever the route. A response to a user holding `business` or `trading`, and neither `operations` nor `finance`, SHALL carry no fixed cost, extra cost, extra rate or rebate exception, nor their concepts or reasons, whatever the route. Nor SHALL it carry a target margin, its source, its check, a weighted target, an evaluated margin or a margin before the platform cost, whatever the route; the quality checks, their thresholds and sources and the measurement flag are not money figures and are returned to all four roles on the daily status.

#### Scenario: Finance reads the margin but cannot write the schedules
- **WHEN** a user with only `finance` reads the margin and posts a rebate schedule
- **THEN** the read succeeds and the write is rejected with 403

#### Scenario: Trading reads the delivery status, writes a carry-over and reads its own roles, and nothing else
- **WHEN** a user with only `trading` calls each route
- **THEN** the delivery status, `PUT /flights/{flight_id}/carryover` and `GET /users/me` are let through
- **AND** any other route is rejected with 403

#### Scenario: Finance adjusts and reviews but does not carry over
- **WHEN** a user with only `finance` adjusts a flight's billing, marks a campaign reviewed, sets a carry-over's billable flag and writes a carry-over
- **THEN** the first three are let through and the carry-over is rejected with 403

#### Scenario: Trading cannot see or set the billing
- **WHEN** a user with only `trading` reads `GET /billing`, downloads `GET /billing/export`, posts an adjustment or sets a carry-over's billable flag
- **THEN** each request is rejected with 403 and the body carries no amount

#### Scenario: Business and trading receive no money fields
- **WHEN** a user with only `business`, or only `trading`, reads the delivery status
- **THEN** no cost, revenue, billing, rebate or margin field appears in the response

#### Scenario: The carry-over response to trading carries volumes only
- **WHEN** a user with only `trading` writes a carry-over
- **THEN** the response carries volumes, the carry-over's reason, author and date, and no amount, no billable flag, no adjustment and no adjustment reason

#### Scenario: Only operations records the costs and the exception
- **WHEN** a user with only `finance` posts a fixed cost, an extra cost or a rebate exception
- **THEN** each request is rejected with 403 and nothing is written
- **AND** the same user reads `GET /margin/campaigns/{campaign_id}/costs` with 200

#### Scenario: Business and trading cannot see the costs
- **WHEN** a user with only `business`, or only `trading`, reads `GET /margin/campaigns/{campaign_id}/costs` or posts any of the three
- **THEN** each request is rejected with 403 and the body carries no amount, rate, concept or reason
- **AND** the campaign read of `business` and the delivery status of both carry no fixed cost, extra cost, extra rate or rebate exception

#### Scenario: Only operations records the targets, the thresholds and the measurement flag
- **WHEN** a user with only `finance` posts a default target margin, a default threshold, a campaign or line target margin, a campaign or line threshold or a measurement flag
- **THEN** each request is rejected with 403 and nothing is written
- **AND** the same user reads `GET /targets/defaults` and `GET /targets/campaigns/{campaign_id}` with 200

#### Scenario: Business and trading cannot see the targets
- **WHEN** a user with only `business`, or only `trading`, reads either `GET /targets` route or posts any of the five
- **THEN** each request is rejected with 403 and the body carries no target margin or threshold
- **AND** the daily status of both carries quality checks and no target margin, target check or margin before the platform cost
