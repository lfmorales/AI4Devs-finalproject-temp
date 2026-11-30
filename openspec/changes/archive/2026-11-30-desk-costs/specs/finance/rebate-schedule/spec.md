## MODIFIED Requirements

### Requirement: The rate is resolved by an ordered ladder

The system SHALL resolve the rebate rate of a flight by walking the following eight steps from the first to the last, in the schedule table in force on `flight_start`, SHALL stop at the first match, and SHALL record which step produced the rate:

1. agency, channel and scope;
2. agency and channel, any scope;
3. agency alone;
4. holding group, channel and scope;
5. holding group and channel, any scope;
6. holding group alone;
7. the most recent earlier table, restarting at step 1;
8. an explicit 0 % recorded with its reason.

Step 7 is **deferred**: until it is implemented the walk goes from step 6 to step 8.

A flight whose campaign has a rebate exception in force (`finance/rebate-exception`) SHALL take its rate from that exception instead, recorded at step 0, before step 1: with no schedule, no source year and no zero reason. The ladder is still walked for it, only to find the counter it accrues on (`finance/rebate-accrual`); a flight whose campaign has no exception in force, or whose latest exception returns it to the scale, is resolved by the eight steps as before.

#### Scenario: An agency exception wins over its group
- **WHEN** a flight's agency has a schedule of its own matching at step 1, 2 or 3
- **THEN** the agency's schedule is used
- **AND** the group's schedule is not consulted

#### Scenario: Scope narrows before it widens
- **WHEN** a schedule exists for the group and channel both with and without a scope
- **THEN** the one matching the line's scope (step 4) is used in preference to the scopeless one (step 5)

#### Scenario: A channel-less schedule applies to every channel
- **WHEN** only a group-level schedule with no channel exists
- **THEN** it applies at step 6 to a flight of any channel

#### Scenario: Each step is recorded
- **WHEN** a rate is resolved at any of the steps
- **THEN** the number of the step that produced it is recorded

#### Scenario: No schedule anywhere resolves to zero, explicitly
- **WHEN** no schedule is found at any implemented step for a flight's group
- **THEN** the rate is zero, resolved at step 8
- **AND** it is recorded as an explicit zero with its reason, distinguishable from a negotiated zero
- **AND** the reason is `no_schedule_for_year` when no schedule of any group is in force on `flight_start`, and `no_schedule` when schedules are in force but none matches the flight's group

#### Scenario: A negotiated zero is not a defaulted zero
- **WHEN** the schedule that matches has a single bracket at 0 %
- **THEN** the rate is zero, resolved at the step that matched (1 to 6), with no zero reason

#### Scenario: The resolution is traceable
- **WHEN** any rate is resolved
- **THEN** the step that produced it, the source year and whether it came from an agency exception are all recorded
- **AND** the source year is the year of `valid_from` of the schedule that matched, and none at steps 0 and 8

#### Scenario: A schedule in force on the first of January belongs to the new year
- **WHEN** a flight starts on 1 January
- **THEN** the schedule in force on that day is the one used, and the year of the flight is the new year

#### Scenario: A campaign exception comes before the ladder
- **WHEN** a flight's agency has a schedule matching at step 1 and its campaign has a fixed rate of 0.05 in force
- **THEN** its rate is 5 %, recorded at step 0 with no schedule and no source year
- **AND** it accrues on the counter of its agency, the one step 1 gives it

#### Scenario: A campaign returned to the scale is walked again
- **WHEN** the same campaign's latest exception is `schedule`
- **THEN** its flights not frozen are resolved at step 1 again
