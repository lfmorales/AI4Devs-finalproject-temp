import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";

/** The link of the navigation and the heading of the screen, and the dialog of a campaign. */
export const TARGETS_TITLE = "Objetivos y umbrales";
export const DIALOG_TITLE = "Objetivos y avisos de la campaña";

/** A value of the settings: a region of the screen or of the dialog, named by its title. */
export function block(scope: Page | Locator, title: string): Locator {
  return scope.getByRole("region", { name: title, exact: true });
}

/** «En vigor: …» of a block that has a value of its own. */
export const inForce = (scope: Locator): Locator => scope.getByText(/^En vigor:/);
/** «Valor aplicado: … · <source>» of a line's block. */
export const applied = (scope: Locator): Locator => scope.getByText(/^Valor aplicado:/);

/** Types a percentage, as text, in the form of a block and saves it. */
export async function saveValue(scope: Locator, value: string): Promise<void> {
  await scope.getByLabel("Valor (%)").fill(value);
  await scope.getByRole("button", { name: "Guardar", exact: true }).click();
}

/** The history of a block: its rows, latest first. */
export const historyOf = (scope: Locator): Locator => scope.getByRole("list", { name: "Historial" }).getByRole("listitem");

/** The link of the navigation. */
export const targetsLink = (page: Page): Locator => page.getByRole("navigation", { name: "Principal" }).getByRole("link", { name: TARGETS_TITLE });

/**
 * Remembers a dialog's element, to prove later that it is still that one, open and attached: a dialog that closed and
 * opened again would be another element, with its fields empty.
 */
export async function rememberDialog(dialog: Locator): Promise<{ stillOpen: () => Promise<boolean> }> {
  const handle = await dialog.elementHandle();
  expect(handle, "the dialog is on the page").not.toBeNull();
  return { stillOpen: () => (handle as NonNullable<typeof handle>).evaluate((element) => element.isConnected && (element as HTMLDialogElement).open) };
}

/** What shows a margin figure of the control desk: the target, its warning and the margin before the platform cost. */
export const TARGET_TEXT = /Bajo objetivo|Margen sin coste de plataforma|Objetivo ponderado|Margen evaluado|Objetivo [\d.,]+\s%\s·/;

/** Every key of a JSON value, at any depth. */
export function keysOf(value: unknown): Set<string> {
  if (Array.isArray(value)) return new Set(value.flatMap((item) => [...keysOf(item)]));
  if (value !== null && typeof value === "object") {
    return new Set(Object.entries(value).flatMap(([key, item]) => [key, ...keysOf(item)]));
  }
  return new Set();
}

/** The words no key of trading's daily status may carry: a money figure or a target margin. */
export const MONEY_WORDS = ["cost", "cpm", "margin", "rebate", "revenue", "price", "platform", "amount", "fee", "euro", "money", "spend", "gross", "buyer"];
export const TARGET_MARGIN_WORDS = ["target_margin", "target_check", "evaluated_margin", "weighted"];

/** The seven routes of /targets, with a body each accepts, for a campaign. */
export function targetsRoutes(campaignId: number): { method: "GET" | "POST"; path: string; body?: object }[] {
  return [
    { method: "GET", path: "targets/defaults" },
    { method: "POST", path: "targets/defaults/target-margins", body: { channel_family: "display", target_margin_pct: "40.00" } },
    { method: "POST", path: "targets/defaults/quality-thresholds", body: { format_kind: "video", metric: "ctr", threshold_pct: "0.10" } },
    { method: "GET", path: `targets/campaigns/${campaignId}` },
    { method: "POST", path: `targets/campaigns/${campaignId}/target-margins`, body: { campaign_line_id: null, target_margin_pct: "35.00" } },
    { method: "POST", path: `targets/campaigns/${campaignId}/quality-thresholds`, body: { campaign_line_id: null, format_kind: "display", metric: "ctr", threshold_pct: "0.30" } },
    { method: "POST", path: `targets/campaigns/${campaignId}/measurement`, body: { measurement: false } },
  ];
}

/** The daily status as the API gives it to the profile of `api`. */
export async function readStatus(api: APIRequestContext): Promise<StatusRow[]> {
  const response = await api.get("campaign-status");
  expect(response.ok(), "GET /api/campaign-status").toBe(true);
  return (await response.json()) as StatusRow[];
}

export interface QualityCheck {
  metric: string;
  status: string;
  value_pct: string | null;
  threshold_pct: string;
  threshold_source: string;
  denominator: number;
}

export interface StatusRow {
  campaign: { id: number; name: string };
  quality_checks: QualityCheck[];
  quality_flag: boolean;
  measurement_campaign: boolean;
  pacing_flag: boolean;
  missing_data_flag: boolean;
}

/** Sets (or, with null, takes back to the inherited value) the target margin of a campaign, as operations. */
export async function setCampaignTarget(api: APIRequestContext, campaignId: number, value: string | null): Promise<void> {
  const response = await api.post(`targets/campaigns/${campaignId}/target-margins`, { data: { campaign_line_id: null, target_margin_pct: value } });
  expect(response.status(), `POST targets/campaigns/${campaignId}/target-margins`).toBe(201);
}

/** The «provisional» legend of a flight: its own element, not the word inside the help of «Bajo objetivo». */
export const provisionalLegend = (warnings: Locator): Locator => warnings.locator(".flight-legend").filter({ hasText: /^provisional$/ });
