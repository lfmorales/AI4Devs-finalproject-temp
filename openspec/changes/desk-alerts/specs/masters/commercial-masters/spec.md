## ADDED Requirements

### Requirement: A format carries its kind

The system SHALL give every format a kind, `display` or `video`, mandatory, which decides the quality thresholds its lines take (`campaign/quality-alerts`). The migration that adds it SHALL set `video` on the formats named `Vídeo` or `Video`, in any case, and `display` on every other format. The masters file SHALL accept an optional `kind` per format, `display` when absent, and SHALL refuse any other value by section and position without echoing it. The masters load SHALL NOT change the kind of a format that already exists, and SHALL reject the whole file, writing nothing, when it names an existing format with a kind different from the stored one, with an error that names the format, the stored kind and the kind in the file; a format named with the kind it already has changes nothing. The development seed, the test fixtures and the example masters file SHALL give `Video` the kind `video`. `GET /masters/formats` SHALL return each format's kind. The kind SHALL NOT be editable through the API.

#### Scenario: The production formats are classified
- **WHEN** the migration runs on a database with the formats `Display` and `Vídeo`
- **THEN** `Display` has the kind `display` and `Vídeo` the kind `video`

#### Scenario: The seed's formats are classified
- **WHEN** the development seed is loaded into an empty database
- **THEN** `Video` has the kind `video` and `Banner` and `Native` the kind `display`

#### Scenario: The masters file names a kind
- **WHEN** the masters file carries a format with the kind `video` and another without a kind
- **THEN** the first is created with the kind `video` and the second with `display`
- **AND** a format with the kind `audio` makes the file invalid, reported as `formats[n]` without its content

#### Scenario: The masters load does not change the kind of an existing format
- **WHEN** the masters file lists `Video` with the kind `display` and `Video` already exists with the kind `video`
- **THEN** the load is rejected, nothing is written, and the error names `Video`, the stored kind `video` and the kind in the file `display`
- **AND** the stored format keeps the kind `video`

#### Scenario: The masters load names an existing format with its own kind
- **WHEN** the masters file lists `Video` with the kind `video` and `Video` already exists with the kind `video`
- **THEN** the load changes nothing for that format and is not rejected

#### Scenario: The picker reads the kind
- **WHEN** `GET /masters/formats` is read
- **THEN** each format carries its id, its name and its kind
