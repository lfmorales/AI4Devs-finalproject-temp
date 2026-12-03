/** Builders of the /targets reads, shaped as the backend's OpenAPI schema (DefaultsResponse, CampaignValuesResponse). */
import type {
  CampaignValues,
  DefaultsResponse,
  LineValues,
  MetricName,
  SettingHistory,
  SettingRow,
  ThresholdHistory,
} from "@/lib/api/targets";

export function row(overrides: Partial<SettingRow> = {}): SettingRow {
  return {
    id: 1, value: "40.00", created_by: 7, created_by_name: "Ana Operaciones", created_at: "2026-10-20T09:30:00",
    ...overrides,
  };
}

/** A default inserted by the migration: no author. */
export function migrationRow(value: string, id = 1): SettingRow {
  return row({ id, value, created_by: null, created_by_name: null, created_at: "2026-09-01T00:00:00" });
}

/** The rows latest first; the first is in force. */
export function history(...rows: SettingRow[]): SettingHistory {
  return { in_force: rows[0] ?? null, history: rows };
}

export function defaults(overrides: Partial<DefaultsResponse> = {}): DefaultsResponse {
  const threshold = (format_kind: "display" | "video", metric: MetricName, value: string, id: number): ThresholdHistory => ({
    format_kind, metric, ...history(migrationRow(value, id)),
  });
  return {
    target_margins: [
      { channel_family: "display", ...history(migrationRow("40.00", 1)) },
      { channel_family: "dooh", ...history(migrationRow("25.00", 2)) },
      { channel_family: "ctv", ...history(migrationRow("25.00", 3)) },
    ],
    thresholds: [
      threshold("display", "ctr", "0.40", 4), threshold("display", "viewability", "65.00", 5),
      threshold("video", "ctr", "0.10", 6), threshold("video", "viewability", "65.00", 7),
      threshold("video", "vtr", "75.00", 8),
    ],
    ...overrides,
  };
}

/** A line of the dialog, taking every value from the defaults. */
export function lineValues(overrides: Partial<LineValues> = {}): LineValues {
  return {
    campaign_line_id: 10, line_number: 1, channel: "Directo",
    target_margin: { ...history(), resolved: { value: "40.00", source: "default" } },
    thresholds: [
      { metric: "ctr", ...history(), resolved: { value: "0.40", source: "default" } },
      { metric: "viewability", ...history(), resolved: { value: "65.00", source: "default" } },
    ],
    ...overrides,
  };
}

export function campaignValues(overrides: Partial<CampaignValues> = {}): CampaignValues {
  const empty = (format_kind: "display" | "video", metric: MetricName): ThresholdHistory => ({ format_kind, metric, ...history() });
  return {
    campaign_id: 1,
    target_margin: history(),
    thresholds: [
      empty("display", "ctr"), empty("display", "viewability"),
      empty("video", "ctr"), empty("video", "viewability"), empty("video", "vtr"),
    ],
    measurement: { in_force: false, history: [] },
    lines: [
      lineValues(),
      lineValues({
        campaign_line_id: 11, line_number: 2, channel: "CTV",
        target_margin: { ...history(), resolved: { value: "25.00", source: "default" } },
        thresholds: [{ metric: "vtr", ...history(), resolved: { value: "75.00", source: "default" } }],
      }),
    ],
    ...overrides,
  };
}
