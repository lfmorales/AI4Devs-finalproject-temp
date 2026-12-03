import { expect, type APIRequestContext, type Locator, type Page } from "@playwright/test";

import { formatDecimalEsEs, formatQuantityEsEs, unitLabel } from "./format";

export type FlightState = "closed" | "pending_close" | "running";

/** The parts of GET /api/margin the specs read, as the backend's OpenAPI schema publishes them. */
export interface FlightMargin {
  flight_id: number;
  period_year: number;
  period_month: number;
  state: FlightState;
  below_cost: boolean;
  zero_sale: boolean;
  revenue: string;
  contracted_revenue: string;
  accrued_days: number;
  window_days: number;
  delivered_impressions: number;
  contracted_impressions: number;
  delivery_metric: "impressions" | "ots";
  delivered: string;
  media_cost: string;
  rebate: string;
  platform_cost: string;
  margin: string;
  margin_pct: string | null;
  volume_commitment: "committed" | "target";
  /** A target flight's served impressions at the line's CPM; null for a committed flight. */
  gross_revenue: string | null;
  /** desk-costs: the delivered impressions at the campaign's extra rate, and the flight's part of the month's fixed cost. */
  extra_cost: string;
  fixed_cost: string;
  /** desk-alerts: the target the flight is checked against, where it came from and what the server decided. */
  target_margin_pct: string | null;
  target_margin_source: "line" | "campaign" | "default" | null;
  target_check: "measurement_campaign" | "no_target" | "no_revenue" | "insufficient_volume" | "below_target" | "on_target";
  provisional: boolean;
  margin_before_platform_cost: string;
  margin_before_platform_cost_pct: string | null;
  rates: {
    rebate_step: number;
    extra_rate: string;
    rebate_exception: { mode: "none" | "fixed_rate"; rate: string | null; counts_towards_counter: boolean } | null;
  };
}

interface Totals {
  revenue: string;
  contracted_revenue: string;
  /** The one commitment below; null when a campaign or the period mixes both. */
  volume_commitment: "committed" | "target" | null;
  gross_revenue: string | null;
}

/** The label of a sale on screen: the target's of a target level, the contract's otherwise. */
export const saleLabel = (commitment: "committed" | "target" | null): string =>
  commitment === "target" ? "Venta objetivo" : "Venta contratada";

export interface LineMargin {
  line_number: number;
  flights: FlightMargin[];
}

export interface CampaignMargin {
  campaign_id: number;
  name: string;
  lines: LineMargin[];
  totals: Totals;
}

export interface MarginResponse {
  campaigns: CampaignMargin[];
}

export interface Month {
  year: number;
  month: number;
}

const MONTH_NAMES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"];
const NO_BREAK_SPACE = " ";

export const FRESH_DATABASE_SKIP_REASON = "la base no está recién sembrada: ejecuta reset-data.sh";
export const NOTHING_TO_CLOSE = "No hay flights pendientes de cierre en este mes";
export const REMOVE_CAMPAIGN_FILTER = "Quita el filtro de campaña para cerrar el mes";
export const PENDING_REVIEW = "Hay campañas pendientes de revisión";

const STATE_LABEL: Record<FlightState, string> = {
  closed: "Cerrado",
  pending_close: "Pendiente de cierre",
  running: "En curso (provisional)",
};

export function monthName(month: number): string {
  return MONTH_NAMES[month - 1] ?? "";
}

export function monthOfYear({ year, month }: Month): string {
  return `${monthName(month)} de ${year}`;
}

/** Today in Madrid, where the application's calendar lives. */
export function madridToday(now: Date = new Date()): { year: number; month: number; day: number } {
  const [year = 0, month = 0, day = 0] = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Madrid" }).format(now).split("-").map(Number);
  return { year, month, day };
}

export function currentMonth(): Month {
  const { year, month } = madridToday();
  return { year, month };
}

/** The month the seeding leaves pending close: the one before today's. */
export function previousMonth(): Month {
  const { year, month } = currentMonth();
  return month === 1 ? { year: year - 1, month: 12 } : { year, month: month - 1 };
}

export function isoDate(year: number, month: number, day: number): string {
  return `${year}-${String(month).padStart(2, "0")}-${String(day).padStart(2, "0")}`;
}

export function lastDayOf({ year, month }: Month): number {
  return new Date(Date.UTC(year, month, 0)).getUTCDate();
}

export const money = (value: string): string => `${formatDecimalEsEs(value)}${NO_BREAK_SPACE}€`;
export const percent = (value: string | null): string => (value === null ? "—" : `${formatDecimalEsEs(value)}${NO_BREAK_SPACE}%`);
export const integer = (value: number): string => formatDecimalEsEs(String(value));

/** «Entregado X de Y OTS» or «… impresiones», from what GET /api/margin gives for a flight. */
export const deliveryLegend = (flight: FlightMargin): string =>
  `Entregado ${formatQuantityEsEs(flight.delivered)} de ${integer(flight.contracted_impressions)} ${unitLabel(flight.delivery_metric)}`;

/**
 * What a flight's extra cost should be: its delivered impressions at `ratePerThousand` euros per thousand, rounded
 * once, half up, to the cent, as the backend does. Computed in whole numbers: the rate is given in cents per thousand.
 */
export function extraCostOf(deliveredImpressions: number, centsPerThousand: number): string {
  const cents = Math.floor((deliveredImpressions * centsPerThousand + 500) / 1000);
  return `${Math.floor(cents / 100)}.${String(cents % 100).padStart(2, "0")}`;
}

export async function readMargin(api: APIRequestContext, month?: Month): Promise<MarginResponse> {
  const query = month === undefined ? "" : `?year=${month.year}&month=${month.month}`;
  const response = await api.get(`margin${query}`);
  expect(response.ok(), `GET /api/margin${query}`).toBe(true);
  return (await response.json()) as MarginResponse;
}

/**
 * What every E2E does before it closes a month (committed-billing-and-review): mark reviewed, through
 * POST /api/billing/reviews, each campaign of the month that GET /api/margin lists and that is not closed yet. A campaign
 * already reviewed answers 200 and writes nothing; any other refusal fails the test, with its code. The DSPs' last day
 * comes from the seeds (reset-data.sh).
 */
export async function reviewMonth(api: APIRequestContext, month: Month): Promise<void> {
  const margin = await readMargin(api, month);
  for (const campaign of margin.campaigns) {
    const flights = campaign.lines.flatMap((line) => line.flights);
    if (flights.every((flight) => flight.state === "closed")) continue;
    const response = await api.post("billing/reviews", { data: { campaign_id: campaign.campaign_id, ...month } });
    expect([200, 201], `reviewing ${campaign.name} in ${month.year}-${month.month}: ${await response.text()}`).toContain(
      response.status(),
    );
  }
}

export function flightsOf(margin: MarginResponse): FlightMargin[] {
  return margin.campaigns.flatMap((campaign) => campaign.lines.flatMap((line) => line.flights));
}

export function hasPendingClose(margin: MarginResponse): boolean {
  return flightsOf(margin).some((flight) => flight.state === "pending_close");
}

/** What the closing of a month changes: the amounts of every flight, as strings, by flight. */
export function amountsByFlight(margin: MarginResponse): Record<number, string[]> {
  return Object.fromEntries(
    flightsOf(margin).map((flight) => [
      flight.flight_id,
      [flight.revenue, flight.contracted_revenue, flight.media_cost, flight.rebate, flight.platform_cost, flight.margin, flight.margin_pct ?? "null"],
    ]),
  );
}

export function closedFlightsMessage(closed: number, month: Month): string {
  if (closed === 1) return `Se cerró 1 flight de ${monthOfYear(month)}`;
  return `Se cerraron ${closed} flights de ${monthOfYear(month)}`;
}

/** The filter controls by role and exact name: the cards `Campaña <name>` also carry that word in their label. */
export const yearField = (page: Page): Locator => page.getByRole("textbox", { name: "Año", exact: true });
export const monthField = (page: Page): Locator => page.getByRole("combobox", { name: "Mes", exact: true });
export const campaignField = (page: Page): Locator => page.getByRole("combobox", { name: "Campaña", exact: true });

export async function chooseMonth(page: Page, { year, month }: Month): Promise<void> {
  await yearField(page).fill(String(year));
  await monthField(page).selectOption(monthName(month));
  await expect(page.getByRole("region", { name: "Totales del periodo" })).toBeVisible();
}

/** The summary of a card has no accessible name of its own, so it is opened through the text of its title. */
async function openCard(card: Locator, title: string | RegExp): Promise<void> {
  // force: with names masked the title has pointer-events none and the click goes through to the summary.
  await card.getByText(title).first().click({ force: true });
}

export function campaignCard(page: Page, name: string): Locator {
  return page.getByRole("group", { name: `Campaña ${name}`, exact: true });
}

/** Opens a campaign card, and the card of its only line when asked: a closed card's summary is clicked once. */
export async function openCampaign(page: Page, name: string, line = false): Promise<Locator> {
  const card = campaignCard(page, name);
  await card.getByText(name).first().click({ force: true });
  if (line) await card.getByRole("group", { name: `Línea 1 de ${name}`, exact: true }).getByText(/^Línea 1 ·/).click({ force: true });
  return card;
}

/** Opens every campaign and line card of the margin, so that their flights can be read. */
export async function openAllCards(page: Page, margin: MarginResponse): Promise<void> {
  for (const campaign of margin.campaigns) {
    const card = campaignCard(page, campaign.name);
    await openCard(card, campaign.name);
    for (const line of campaign.lines) {
      const lineCard = card.getByRole("group", { name: `Línea ${line.line_number} de ${campaign.name}`, exact: true });
      await openCard(lineCard, new RegExp(`^Línea ${line.line_number} ·`));
    }
  }
}

/** The cell of a flight row under a column header, found by the header's position. */
export async function flightCell(table: Locator, rowIndex: number, header: string): Promise<Locator> {
  const headers = await table.getByRole("columnheader").allInnerTexts();
  const column = headers.map((text) => text.trim()).indexOf(header);
  expect(column, `the column ${header}`).toBeGreaterThanOrEqual(0);
  return table.getByRole("row").nth(rowIndex + 1).getByRole("cell").nth(column);
}

export function flightsTable(page: Page, campaign: CampaignMargin, line: LineMargin): Locator {
  return page.getByRole("table", { name: `Flights de la línea ${line.line_number} de ${campaign.name}`, exact: true });
}

/** Every flight of the margin shows on screen the state the API gives it. Cards must be open. */
export async function expectStates(page: Page, margin: MarginResponse): Promise<void> {
  for (const campaign of margin.campaigns) {
    for (const line of campaign.lines) {
      const table = flightsTable(page, campaign, line);
      for (const [index, flight] of line.flights.entries()) {
        await expect(await flightCell(table, index, "Estado")).toContainText(STATE_LABEL[flight.state]);
      }
    }
  }
}

/** Chooses the month of the billing screen and waits until it is read. */
export async function chooseBillingMonth(page: Page, month: Month): Promise<void> {
  await page.getByRole("textbox", { name: "Año", exact: true }).fill(String(month.year));
  await page.getByRole("combobox", { name: "Mes", exact: true }).selectOption(monthName(month.month));
  await expect(page.getByRole("status").filter({ hasText: "Cargando facturación…" })).toHaveCount(0);
}
