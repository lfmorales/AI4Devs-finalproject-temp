import type { SettingSource } from "@/lib/format/setting-source";

import type { ApiClient } from "./client";

// Shapes of the /targets routes, as published by the backend's OpenAPI schema (DefaultsResponse,
// CampaignValuesResponse, LineValuesResponse, SettingHistoryResponse and the requests that record a value). Every
// percentage is a decimal string, shown as received and sent as typed: the server validates it.

export type FamilyName = "display" | "dooh" | "ctv";
export type KindName = "display" | "video";
export type MetricName = "ctr" | "viewability" | "vtr";

/** One value that was recorded; a null `value` is «Volver al valor heredado», a null author a migration default. */
export interface SettingRow {
  id: number;
  value: string | null;
  created_by: number | null;
  /** The author's name, or the email when the name is blank; null for a default the migration inserted. */
  created_by_name: string | null;
  created_at: string;
}

/** The latest row is in force; the history lists every row, latest first. */
export interface SettingHistory {
  in_force: SettingRow | null;
  history: SettingRow[];
}

/** The value a line takes, with the level that gave it; null when no level gives one. */
export interface ResolvedValue {
  value: string;
  source: SettingSource;
}

export interface ResolvedHistory extends SettingHistory {
  resolved: ResolvedValue | null;
}

export interface DefaultMarginHistory extends SettingHistory {
  channel_family: FamilyName;
}

export interface ThresholdHistory extends SettingHistory {
  format_kind: KindName;
  metric: MetricName;
}

export interface DefaultsResponse {
  target_margins: DefaultMarginHistory[];
  thresholds: ThresholdHistory[];
}

export interface LineThreshold extends ResolvedHistory {
  metric: MetricName;
}

export interface LineValues {
  campaign_line_id: number;
  line_number: number;
  channel: string;
  target_margin: ResolvedHistory;
  /** One per metric that applies to the line. */
  thresholds: LineThreshold[];
}

export interface MeasurementRow {
  id: number;
  measurement: boolean;
  created_by: number;
  created_by_name: string;
  created_at: string;
}

export interface CampaignValues {
  campaign_id: number;
  target_margin: SettingHistory;
  /** The campaign's, per format kind and metric. */
  thresholds: ThresholdHistory[];
  measurement: { in_force: boolean; history: MeasurementRow[] };
  lines: LineValues[];
}

export function getDefaults(client: ApiClient): Promise<DefaultsResponse> {
  return client.get<DefaultsResponse>("/targets/defaults");
}

export function campaignTargetsPath(campaignId: number): string {
  return `/targets/campaigns/${campaignId}`;
}

export function getCampaignTargets(client: ApiClient, campaignId: number): Promise<CampaignValues> {
  return client.get<CampaignValues>(campaignTargetsPath(campaignId));
}

export function recordDefaultTargetMargin(client: ApiClient, family: FamilyName, percentage: string): Promise<unknown> {
  return client.post("/targets/defaults/target-margins", { channel_family: family, target_margin_pct: percentage });
}

export function recordDefaultThreshold(
  client: ApiClient, kind: KindName, metric: MetricName, percentage: string,
): Promise<unknown> {
  return client.post("/targets/defaults/quality-thresholds", { format_kind: kind, metric, threshold_pct: percentage });
}

/** A target margin of the campaign (`lineId` null) or of one line; a null percentage is «Volver al valor heredado». */
export function recordCampaignTargetMargin(
  client: ApiClient, campaignId: number, lineId: number | null, percentage: string | null,
): Promise<unknown> {
  return client.post(`${campaignTargetsPath(campaignId)}/target-margins`, {
    campaign_line_id: lineId, target_margin_pct: percentage,
  });
}

/** A threshold of the campaign for a kind, or of one line (which names no kind); null is «Volver al valor heredado». */
export function recordCampaignThreshold(
  client: ApiClient, campaignId: number,
  target: { lineId: number } | { kind: KindName }, metric: MetricName, percentage: string | null,
): Promise<unknown> {
  const scope = "lineId" in target
    ? { campaign_line_id: target.lineId }
    : { campaign_line_id: null, format_kind: target.kind };
  return client.post(`${campaignTargetsPath(campaignId)}/quality-thresholds`, { ...scope, metric, threshold_pct: percentage });
}

export function recordMeasurement(client: ApiClient, campaignId: number, measurement: boolean): Promise<unknown> {
  return client.post(`${campaignTargetsPath(campaignId)}/measurement`, { measurement });
}
