## MODIFIED Requirements

### Requirement: Equativ delivery is read from one asynchronous report per run

The system SHALL read the delivery of Equativ, for the window of a run, from one asynchronous report created with `POST /async-report` on the Equativ demand API, authenticated with the client-credentials token of the configured Equativ application. The report SHALL ask, with the time zone `Etc/UTC` and the use case `RTB`, for the dimensions `day`, `auctionPackageDealId` and `auctionPackageDealName` and the metrics `impressions`, `companyCurrencySpend`, `paidBuyerConnectCompanyVendorCostCompanyCurrency`, `paidBuyerConnectThirdPartyVendorCostCompanyCurrency`, `paidBuyerConnectAudienceVendorCostCompanyCurrency`, `clicks`, `viewableImpressions`, `notMeasurableImpressions` and `videoComplete`, with no filter, from the window's first day at 00:00 UTC to the day after its last day at 00:00 UTC, because Equativ's end date is exclusive. It SHALL carry no scheduling and no post-processing configuration, so that Equativ sends no email and writes no file. The run SHALL wait for the report's execution, asking every 30 seconds for at most 15 minutes, until its status is `PostProcessingSuccessful`; any other final status, or no final status within 15 minutes, SHALL fail the run. The rows SHALL be read from the report's preview, in pages of 100, until as many rows as the preview's `totalRows` have been read; a preview that is not ready or that yields a different number of rows SHALL fail the run. The download link SHALL NOT be fetched, and the report SHALL NOT be deleted. The batch SHALL record the report's identifier as its source as soon as the report is created, in a transaction of its own, so that a run that fails afterwards still names its report.

#### Scenario: One report covers the window
- **WHEN** an Equativ run ingests the window from 2026-11-17 to 2026-11-23
- **THEN** one report is created with `startDate` `2026-11-17T00:00:00.000Z`, `endDate` `2026-11-24T00:00:00.000Z` and `timezone` `Etc/UTC`
- **AND** it has no scheduling and no post-processing configuration
- **AND** its metrics include `notMeasurableImpressions`

#### Scenario: The run waits for the report
- **WHEN** the report's execution reads `PubSubPublishSuccessful` and, 30 seconds later, `PostProcessingSuccessful`
- **THEN** the run reads the preview after the second answer

#### Scenario: A report that never finishes fails the run
- **WHEN** the execution has no final status 15 minutes after the report was created
- **THEN** the run fails with a failed batch and no part of the window is stored

#### Scenario: The preview is read page by page
- **WHEN** the preview reports 238 rows in total
- **THEN** the run reads three pages of 100, 100 and 38 rows and ingests the 238

#### Scenario: A short preview fails the run
- **WHEN** the pages of the preview yield fewer rows than its `totalRows`
- **THEN** the run fails as a format error and no part of the window is stored

#### Scenario: The report is traceable from the batch
- **WHEN** an Equativ run succeeds
- **THEN** its batch records the route `api`, the DSP Equativ, the window and the report's identifier as its source

#### Scenario: A failed run still names its report
- **WHEN** an Equativ run fails after its report was created, while waiting for it or reading its preview
- **THEN** its batch has a failed outcome and records the report's identifier as its source

### Requirement: Equativ rows are read with their amounts and keyed by the auction package

The system SHALL read each row of the Equativ report as one day of delivery of one auction package. The pair that identifies it SHALL be the `auctionPackageDealId` as text in both the external campaign and the external line item identifier. A row whose `auctionPackageDealId` is empty or `0` SHALL be treated as delivery without an attributed line item. The day SHALL be read from `day`, which arrives as `YYYY-MM-DDTHH:MM:SS`, keeping only the date. Impressions, clicks, viewable impressions, not-measurable impressions and video completions SHALL be read as whole numbers from `impressions`, `clicks`, `viewableImpressions`, `notMeasurableImpressions` and `videoComplete`. The measurable impressions of a row SHALL be its impressions minus its not-measurable impressions; a row whose not-measurable impressions exceed its impressions SHALL fail the run as a format error. The buyer's spend, the reported revenue, the third-party data cost and the audience data cost SHALL be read as exact decimals from the text of `companyCurrencySpend`, `paidBuyerConnectCompanyVendorCostCompanyCurrency` (Equativ's «Total Curator Margin»), `paidBuyerConnectThirdPartyVendorCostCompanyCurrency` and `paidBuyerConnectAudienceVendorCostCompanyCurrency`, never through a binary floating-point number. Equativ reports no media cost, so the media cost SHALL be zero; OTS SHALL be zero and the banner size, screen and line format empty. A missing column, an empty cell or a value that cannot be read SHALL fail the run as a format error.

#### Scenario: A row becomes one day of one package
- **WHEN** a row reports `day` `2026-11-19T00:00:00`, package `900000001`, 61,628 impressions, a spend of 338.954 and a total curator margin of 271.1632
- **THEN** it is one day of delivery dated 2026-11-19 for the pair (`900000001`, `900000001`)
- **AND** it carries 61,628 impressions, a buyer's spend of exactly 338.954000, a reported revenue of exactly 271.163200 and a media cost of zero

#### Scenario: The measurable impressions come from the not-measurable ones
- **WHEN** a row reports 61,628 impressions, 1,628 not-measurable impressions and 39,000 viewable impressions
- **THEN** it carries 60,000 measurable impressions and 39,000 viewable impressions

#### Scenario: More not-measurable impressions than impressions fail the run
- **WHEN** a row reports 1,000 impressions and 1,001 not-measurable impressions, or lacks the `notMeasurableImpressions` column
- **THEN** the run fails as a format error and no part of the window is stored

#### Scenario: Days stored before keep zero measurable impressions until ingested again
- **WHEN** an Equativ day was stored before the not-measurable impressions were read and is outside the window of every later run
- **THEN** it keeps zero measurable impressions
- **AND** a run with `--date` whose window covers it stores its measurable impressions

#### Scenario: The data costs are read separately
- **WHEN** a row reports a third-party data cost of 0 and an audience data cost of 1.25
- **THEN** its third-party data cost is 0 and its audience data cost is exactly 1.250000

#### Scenario: A row without a package is unattributed
- **WHEN** a row reports `auctionPackageDealId` `0`
- **THEN** it is counted on the batch among the ignored rows and no exception is recorded for it

#### Scenario: An unreadable amount fails the run
- **WHEN** a row reports `n/a` as its spend, or the report lacks the `videoComplete` column
- **THEN** the run fails as a format error and no part of the window is stored
