import { appAlert } from "../support/alerts";
import { registerCampaign } from "../support/campaigns";
import { expect, signInAs, test } from "../support/fixtures";
import {
  amountsByFlight, campaignCard, campaignField, chooseBillingMonth, chooseMonth, closedFlightsMessage, currentMonth, deliveryLegend, expectStates, flightCell, flightsOf,
  flightsTable, FRESH_DATABASE_SKIP_REASON, hasPendingClose, isoDate, lastDayOf, madridToday, money, monthName,
  extraCostOf, monthOfYear, NOTHING_TO_CLOSE, openAllCards, openCampaign, PENDING_REVIEW, percent, previousMonth, readMargin, REMOVE_CAMPAIGN_FILTER, reviewMonth,
  saleLabel,
  type CampaignMargin, type FlightMargin, type LineMargin, type MarginResponse, type Month,
} from "../support/margin";
import { provisionalLegend, setCampaignTarget } from "../support/targets";
import type { Locator, Page } from "@playwright/test";

// The closings are irreversible and the specs share one database. They rely on the order of this file (one worker,
// no parallelism): the reads and the button first, then the access check and the closing order (which clean up
// after themselves), and the real closing and its idempotency last.

const previous = previousMonth();
const current = currentMonth();
const isFirstOfMonth = madridToday().day === 1;
// The Deal demo of seed_margin_demo: a target line on Equativ whose previous month is the worked example.
const DEAL_DEMO = "DEMO-MARGEN-DEAL";

let closedAndKept: { before: MarginResponse; closedFlights: number } | null = null;

// desk-costs. The label of an exempted flight, literally as finance/margin-reporting gives it, and the campaigns whose
// costs the specs below record before the real closing freezes them.
const EXCEPTION_LABEL = "Tasa fija 5\u00a0%, no suma al contador";
const NO_COST_DEMO = "DEMO-EXC-AUSENCIA";
let costed: string | null = null;
// desk-alerts: the campaign whose target margin is set before the real closing freezes it, and what the API gave then.
const TARGETED_DEMO = "DEMO-MARGEN-CERRADO";
const CAMPAIGN_TARGET = "99.00";
let targeted: { campaignId: number; flight: FlightMargin } | null = null;
let extraOnDemo: { name: string; expected: string } | null = null;

// The screen puts a no-break space before € and %, and money() of the support a plain one: any space matches either.
const literal = (text: string): string => text.replace(/[.*+?^${}()|[\]\\]/g, "\\$&").replace(/[ \u00a0]/g, "\\s");

const costsOf = (margin: MarginResponse, name: string): { campaign: CampaignMargin; line: LineMargin; flight: FlightMargin } => {
  const campaign = margin.campaigns.find((candidate) => candidate.name === name);
  expect(campaign, `${name} in GET /api/margin`).toBeDefined();
  const line = (campaign as CampaignMargin).lines[0] as LineMargin;
  return { campaign: campaign as CampaignMargin, line, flight: line.flights[0] as FlightMargin };
};

async function headersOf(table: Locator): Promise<string[]> {
  await expect(table).toBeVisible();
  return (await table.getByRole("columnheader").allInnerTexts()).map((text) => text.trim());
}

test.describe("the margin of the previous month, pending close", () => {
  test("shows the state, the contracted sale and the accrued revenue of every campaign as the API gives them", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, previous);
    test.skip(!hasPendingClose(margin), FRESH_DATABASE_SKIP_REASON);

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await openAllCards(page, margin);

    await expectStates(page, margin);
    expect(flightsOf(margin).some((flight) => flight.state === "pending_close")).toBe(true);
    for (const campaign of margin.campaigns) {
      const summary = campaignCard(page, campaign.name).locator(":scope > summary");
      // A target campaign (the Deal demo) names its sale «Venta objetivo».
      await expect(summary).toContainText(`${saleLabel(campaign.totals.volume_commitment)} ${money(campaign.totals.contracted_revenue)}`);
      // Every flight of the previous month has ended: its billing is «Facturable», not «Facturable a la fecha».
      await expect(summary).toContainText(`Facturable ${money(campaign.totals.revenue)}`);
      for (const line of campaign.lines) {
        const table = flightsTable(page, campaign, line);
        for (const [index, flight] of line.flights.entries()) {
          await expect(await flightCell(table, index, saleLabel(flight.volume_commitment))).toHaveText(money(flight.contracted_revenue));
          await expect(await flightCell(table, index, "Facturable")).toHaveText(money(flight.revenue));
        }
      }
    }
  });
});

test.describe("the Deal demo of the previous month", () => {
  test("its flight is the worked example: «Venta objetivo», «Bruto» and the margin of GET /api/margin", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, previous);
    const deal = margin.campaigns.find((campaign) => campaign.name === DEAL_DEMO);
    expect(deal, `${DEAL_DEMO} in GET /api/margin: run reset-data.sh`).toBeDefined();
    const campaign = deal as CampaignMargin;
    const [line] = campaign.lines;
    const [flight] = line?.flights ?? [];
    // The worked example of the change: a target of 1,000,000 at 5.00 €, 1,100,000 served, 4,400.00 € reported.
    expect([flight?.volume_commitment, flight?.contracted_revenue, flight?.revenue, flight?.gross_revenue, flight?.margin]).toEqual(
      ["target", "5000.00", "4400.00", "5500.00", "2750.00"],
    );

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await openAllCards(page, { campaigns: [campaign] });

    const summary = campaignCard(page, DEAL_DEMO).locator(":scope > summary");
    await expect(summary).toContainText(`Venta objetivo ${money(campaign.totals.contracted_revenue)}`);
    await expect(summary).toContainText(`Bruto ${money(campaign.totals.gross_revenue ?? "")}`);
    const table = flightsTable(page, campaign, line as LineMargin);
    await expect(await flightCell(table, 0, "Venta objetivo")).toHaveText(money("5000.00"));
    await expect(await flightCell(table, 0, "Facturable")).toHaveText(money("4400.00"));
    await expect(await flightCell(table, 0, "Bruto")).toHaveText(money("5500.00"));
    await expect(await flightCell(table, 0, "Margen")).toHaveText(money("2750.00"));
    await expect(await flightCell(table, 0, "% de margen")).toHaveText(percent("62.50"));
  });
});

test.describe("the margin of the current month, running", () => {
  test.skip(isFirstOfMonth, "Today (Madrid) is the first of the month: no flight of this month has started yet.");

  test("shows the state, the days and the delivery of every running flight as the API gives them", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, current);
    const running = flightsOf(margin).filter((flight) => flight.state === "running");
    test.skip(running.length === 0, FRESH_DATABASE_SKIP_REASON);

    await page.goto("/margin");
    await chooseMonth(page, current);
    await openAllCards(page, margin);

    await expectStates(page, margin);
    for (const campaign of margin.campaigns) {
      for (const line of campaign.lines) {
        const table = flightsTable(page, campaign, line);
        for (const [index, flight] of line.flights.entries()) {
          if (flight.state === "running") {
            await expect(await flightCell(table, index, "Estado")).toContainText(`${flight.accrued_days} de ${flight.window_days} días`);
          }
          await expect(await flightCell(table, index, "Entrega")).toHaveText(deliveryLegend(flight));
        }
      }
    }
  });

  test("says OTS on the DOOH demo flights and impresiones on those of the DEMO Channel", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, current);
    const dooh = margin.campaigns.find((campaign) => campaign.name === "DEMO-MARGEN-DOOH");
    const impressions = margin.campaigns.find((campaign) => campaign.name === "DEMO-MARGEN-CURSO");
    expect(dooh, "the DOOH demo campaign is in GET /api/margin: run reset-data.sh").toBeDefined();
    expect(impressions, "the DEMO Channel demo campaign is in GET /api/margin").toBeDefined();
    if (dooh === undefined || impressions === undefined) return;

    await page.goto("/margin");
    await chooseMonth(page, current);
    await openAllCards(page, margin);

    for (const [campaign, metric] of [[dooh, "ots"], [impressions, "impressions"]] as const) {
      for (const line of campaign.lines) {
        const table = flightsTable(page, campaign, line);
        for (const [index, flight] of line.flights.entries()) {
          expect(flight.delivery_metric).toBe(metric);
          const legend = await flightCell(table, index, "Entrega");
          await expect(legend).toHaveText(deliveryLegend(flight));
          await expect(legend).toContainText(metric === "ots" ? /de [\d.]+ OTS$/ : /de [\d.]+ impresiones$/);
        }
      }
    }
  });

  test("labels a negative margin and a flight without a sale exactly where the API raises them", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, current);
    const flights = flightsOf(margin);
    test.skip(!flights.some((flight) => flight.below_cost) || !flights.some((flight) => flight.zero_sale), FRESH_DATABASE_SKIP_REASON);

    await page.goto("/margin");
    await chooseMonth(page, current);
    await openAllCards(page, margin);

    for (const campaign of margin.campaigns) {
      for (const line of campaign.lines) {
        const table = flightsTable(page, campaign, line);
        for (const [index, flight] of line.flights.entries()) {
          const warnings = await flightCell(table, index, "Avisos");
          if (flight.below_cost) await expect(warnings).toContainText("Margen negativo");
          else await expect(warnings).not.toContainText("Margen negativo");
          if (flight.zero_sale) await expect(warnings).toContainText("Sin venta");
          else await expect(warnings).not.toContainText("Sin venta");
          await expect(await flightCell(table, index, "% de margen")).toHaveText(percent(flight.margin_pct));
        }
      }
    }
    // The API gives a null percentage only for the flights with no revenue, and the screen shows a dash there: a flight
    // without a sale, or a committed flight that has billed nothing yet, since a committed flight earns its billing, the
    // lesser of delivered and contracted (committed-billing-and-review). The running demo flights with no delivery, such
    // as the exceptions demo's, are of the second kind.
    expect(flights.filter((flight) => flight.margin_pct === null).every((flight) => flight.revenue === "0.00")).toBe(true);
    expect(flights.filter((flight) => flight.zero_sale).every((flight) => flight.margin_pct === null)).toBe(true);
  });
});

test.describe("the close-month button", () => {
  test("is off with a campaign filter, with the reason", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, previous);
    const campaign = margin.campaigns[0];
    test.skip(campaign === undefined, FRESH_DATABASE_SKIP_REASON);

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await campaignField(page).selectOption(String(campaign?.campaign_id));

    const button = page.getByRole("button", { name: "Cerrar mes" });
    await expect(button).toBeDisabled();
    await expect(button).toHaveAccessibleDescription(REMOVE_CAMPAIGN_FILTER);
  });

  test("is off in a month with only running flights, with the reason", async ({ operationsSession: page, api }) => {
    const margin = await readMargin(api, current);
    test.skip(hasPendingClose(margin), FRESH_DATABASE_SKIP_REASON);

    await page.goto("/margin");
    await chooseMonth(page, current);

    const button = page.getByRole("button", { name: "Cerrar mes" });
    await expect(button).toBeDisabled();
    await expect(button).toHaveAccessibleDescription(NOTHING_TO_CLOSE);
  });

  test("is off while a campaign of the month is pending review, with the reason", async ({ operationsSession: page, api }) => {
    test.skip(!hasPendingClose(await readMargin(api, previous)), FRESH_DATABASE_SKIP_REASON);
    const billing = await api.get(`billing?year=${previous.year}&month=${previous.month}`);
    const states = ((await billing.json()) as { campaigns: { review_state: string }[] }).campaigns.map((c) => c.review_state);
    test.skip(!states.includes("pending_review"), "Las campañas del mes previo ya están revisadas: ejecuta reset-data.sh.");

    await page.goto("/margin");
    await chooseMonth(page, previous);

    const button = page.getByRole("button", { name: "Cerrar mes" });
    await expect(button).toHaveAccessibleDescription(PENDING_REVIEW);
    await expect(button).toBeDisabled();
  });

  test("is on in a month with a flight pending close once every campaign of it is reviewed", async ({ operationsSession: page, api }) => {
    test.skip(!hasPendingClose(await readMargin(api, previous)), FRESH_DATABASE_SKIP_REASON);
    await reviewMonth(api, previous);

    await page.goto("/margin");
    await chooseMonth(page, previous);

    await expect(page.getByRole("button", { name: "Cerrar mes" })).toBeEnabled();
  });
});

test.describe("the access to the closing", () => {
  test("shows 'Acceso denegado' when the closing answers 403", async ({ operationsSession: page, api }) => {
    test.skip(!hasPendingClose(await readMargin(api, previous)), FRESH_DATABASE_SKIP_REASON);
    await reviewMonth(api, previous); // the button is on only once the month is reviewed
    await page.route(/\/api\/margin\/closings$/, (route) =>
      route.fulfill({ status: 403, contentType: "application/json", body: JSON.stringify({ code: "forbidden", message: "simulated" }) }),
    );

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await page.getByRole("button", { name: "Cerrar mes" }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Confirmar cierre" }).click();

    await expect(page.getByRole("heading", { name: "Acceso denegado" })).toBeVisible();
    await expect(page.getByText("No tienes permiso para ver el margen.")).toBeVisible();
  });
});

test.describe("the closing order", () => {
  test("names the earlier month that blocks the closing, and leaves the database able to close", async ({ operationsSession: page, api }) => {
    const earlier: Month = { year: previous.year, month: previous.month - 3 };
    test.skip(earlier.month < 1, "No hay un mes anterior en el mismo año: el mes previo es de enero a marzo.");
    const all = await readMargin(api);
    const staleBefore = flightsOf(all).filter(
      (flight) => flight.state === "pending_close" && (flight.period_year < previous.year || (flight.period_year === previous.year && flight.period_month < previous.month)),
    );
    test.skip(staleBefore.length > 0, "Ya hay flights pendientes de cierre en un mes anterior al previo: ejecuta reset-data.sh en lugar de apilar más.");
    test.skip(!hasPendingClose(await readMargin(api, previous)), FRESH_DATABASE_SKIP_REASON);

    const name = `E2E-ORDEN-${Date.now()}`;
    let registered = false;
    try {
      await registerCampaign(api, {
        name,
        start: isoDate(earlier.year, earlier.month, 1),
        end: isoDate(earlier.year, earlier.month, lastDayOf(earlier)),
        orderReceivedOn: isoDate(earlier.year, earlier.month, 1),
      });
      registered = true;
      await reviewMonth(api, previous); // the button is on only once the month is reviewed

      await page.goto("/margin");
      await chooseMonth(page, previous);
      await page.getByRole("button", { name: "Cerrar mes" }).click();
      await page.getByRole("dialog").getByRole("button", { name: "Confirmar cierre" }).click();

      await expect(appAlert(page)).toHaveText(
        `Hay un mes anterior sin cerrar: ${monthOfYear(earlier)}. Ciérralo antes de cerrar ${monthOfYear(previous)}.`,
      );
      expect(hasPendingClose(await readMargin(api, previous)), "nothing was closed").toBe(true);
    } finally {
      if (registered) {
        await reviewMonth(api, earlier);
        const cleanup = await api.post("margin/closings", { data: earlier });
        expect(cleanup.ok(), `closing ${monthName(earlier.month)} again to leave the database able to close`).toBe(true);
      }
    }
  });
});

test.describe("the costs of a campaign, before the real closing freezes them", () => {
  test("operations records a fixed cost, an extra rate and an exception in the dialog, which stays open, each with its author", async ({ operationsSession: page, api }) => {
    test.skip(!hasPendingClose(await readMargin(api, previous)), FRESH_DATABASE_SKIP_REASON);
    const name = `E2E-COSTES-${Date.now()}`;
    await registerCampaign(api, {
      name,
      start: isoDate(previous.year, previous.month, 1),
      end: isoDate(previous.year, previous.month, lastDayOf(previous)),
      orderReceivedOn: isoDate(previous.year, previous.month, 1),
    });
    await reviewMonth(api, previous); // reviewed, so that a cost reopens it
    costed = name;

    await page.goto("/margin");
    await chooseMonth(page, previous);
    const card = await openCampaign(page, name);
    await card.getByRole("button", { name: "Costes de la campaña" }).click();
    const dialog = page.getByRole("dialog", { name: "Costes de la campaña" });

    // The fixed cost of the month.
    await dialog.getByLabel("Mes del coste fijo").selectOption(monthOfYear(previous));
    await dialog.getByLabel("Importe (€)").fill("1000,00");
    await dialog.getByLabel("Concepto del coste fijo").fill("Producción E2E");
    await dialog.getByRole("button", { name: "Guardar coste fijo" }).click();
    const fixedPart = dialog.getByRole("region", { name: "Coste fijo por mes", exact: true });
    await expect(fixedPart).toContainText(`${monthOfYear(previous)}: ${money("1000.00")}`);
    await expect(fixedPart.getByRole("listitem")).toHaveText([new RegExp(`^${literal(money("1000.00"))} · Producción E2E · E2E operations · .+ · En vigor$`)]);

    // The extra rate, with the help text of the specification.
    const rate = dialog.getByLabel("Tarifa (€ por mil impresiones)");
    await expect(rate).toHaveAccessibleDescription(/^Solo para costes que el DSP no incluye en su propio coste/);
    await rate.fill("0,50");
    await dialog.getByLabel("Concepto del coste extra").fill("Audiencia E2E");
    await dialog.getByRole("button", { name: "Guardar coste extra" }).click();
    const extraPart = dialog.getByRole("region", { name: "Coste extra", exact: true });
    await expect(extraPart).toContainText("En vigor: 0,5 € por mil impresiones");
    await expect(extraPart.getByRole("listitem")).toHaveText([new RegExp(`^${literal("0,5 € por mil impresiones")} · Audiencia E2E · E2E operations · .+ · En vigor$`)]);

    // A fixed rate of 5 % that does not add to the counter.
    await dialog.getByLabel("Modo").selectOption({ label: "Tasa fija" });
    await dialog.getByLabel("Tasa fija (%)").fill("5");
    const counts = dialog.getByLabel("Suma al contador anual de extraprima");
    await expect(counts).toBeChecked();
    await counts.uncheck();
    await dialog.getByLabel("Motivo de la excepción").fill("Acuerdo E2E");
    await dialog.getByRole("button", { name: "Guardar excepción" }).click();
    const exceptionPart = dialog.getByRole("region", { name: "Excepción de extraprima", exact: true });
    await expect(exceptionPart).toContainText(`En vigor: ${EXCEPTION_LABEL}`);
    await expect(exceptionPart.getByRole("listitem")).toHaveText([new RegExp(`^${literal(EXCEPTION_LABEL)} · Acuerdo E2E · E2E operations · .+ · En vigor$`)]);
    await dialog.getByRole("button", { name: "Cerrar" }).click();

    // The margin read again: the line with costs adds both columns and names the exception beside the rebate.
    const { campaign, line, flight } = costsOf(await readMargin(api, previous), name);
    expect([flight.fixed_cost, flight.extra_cost, flight.rates.rebate_step]).toEqual(["1000.00", "0.00", 0]);
    expect(flight.rates.rebate_exception).toEqual({ mode: "fixed_rate", rate: "0.050000", counts_towards_counter: false });
    await card.getByRole("group", { name: `Línea 1 de ${name}`, exact: true }).getByText(/^Línea 1 ·/).click({ force: true });
    const table = flightsTable(page, campaign, line);
    expect(await headersOf(table)).toEqual(expect.arrayContaining(["Coste extra", "Coste fijo"]));
    await expect(await flightCell(table, 0, "Coste fijo")).toHaveText(money("1000.00"));
    await expect(await flightCell(table, 0, "Coste extra")).toHaveText(money("0.00"));
    await expect(await flightCell(table, 0, "Rebate")).toHaveText(`${money(flight.rebate)} ${EXCEPTION_LABEL}`);

    // A line without costs keeps its columns.
    const plain = costsOf(await readMargin(api, previous), NO_COST_DEMO);
    await openCampaign(page, NO_COST_DEMO, true);
    const plainHeaders = await headersOf(flightsTable(page, plain.campaign, plain.line));
    expect(plainHeaders).not.toContain("Coste extra");
    expect(plainHeaders).not.toContain("Coste fijo");

    // Each cost reopened the review of the month.
    await page.goto("/billing");
    await chooseBillingMonth(page, previous);
    await expect(page.getByRole("region", { name: `Campaña ${name}`, exact: true })).toContainText("Pendiente de revisión");
  });

  test("an extra rate on a demo campaign with deliveries shows delivered × rate / 1000 on its line", async ({ operationsSession: page, api }) => {
    const before = await readMargin(api, previous);
    const demo = before.campaigns.find((candidate) => candidate.name.startsWith("DEMO-") && candidate.lines.length === 1
      && candidate.lines[0]?.flights.length === 1 && candidate.lines[0].flights.every((f) => f.state === "pending_close" && f.volume_commitment === "committed" && f.delivered_impressions > 0));
    test.skip(demo === undefined, "La siembra no tiene en el mes previo una campaña committed con entregas.");
    const name = (demo as CampaignMargin).name;

    await page.goto("/margin");
    await chooseMonth(page, previous);
    const card = await openCampaign(page, name);
    await card.getByRole("button", { name: "Costes de la campaña" }).click();
    const dialog = page.getByRole("dialog", { name: "Costes de la campaña" });
    await dialog.getByLabel("Tarifa (€ por mil impresiones)").fill("0,50");
    await dialog.getByLabel("Concepto del coste extra").fill("Audiencia E2E");
    await dialog.getByRole("button", { name: "Guardar coste extra" }).click();
    await expect(dialog.getByRole("region", { name: "Coste extra", exact: true })).toContainText("En vigor: 0,5 € por mil impresiones");
    await dialog.getByRole("button", { name: "Cerrar" }).click();

    const { campaign, line, flight } = costsOf(await readMargin(api, previous), name);
    const expected = extraCostOf(flight.delivered_impressions, 50);
    expect(flight.extra_cost, `${flight.delivered_impressions} impressions at 0.50 € per thousand`).toBe(expected);
    await card.getByRole("group", { name: `Línea 1 de ${name}`, exact: true }).getByText(/^Línea 1 ·/).click({ force: true });
    const table = flightsTable(page, campaign, line);
    await expect(await flightCell(table, 0, "Coste extra")).toHaveText(money(expected));
    await expect(await flightCell(table, 0, "Coste fijo")).toHaveText(money("0.00"));
    extraOnDemo = { name, expected };
  });

  test("finance reads the costs in the same dialog, without any form", async ({ page }) => {
    test.skip(costed === null, "Operations no registró costes en esta pasada.");
    const name = costed as string;
    await signInAs(page, "finance");

    await page.goto("/margin");
    await chooseMonth(page, previous);
    const card = await openCampaign(page, name);
    await card.getByRole("button", { name: "Costes de la campaña" }).click();
    const dialog = page.getByRole("dialog", { name: "Costes de la campaña" });
    await expect(dialog.getByRole("region", { name: "Coste fijo por mes", exact: true })).toContainText("Producción E2E · E2E operations");
    await expect(dialog.getByRole("region", { name: "Excepción de extraprima", exact: true })).toContainText(`En vigor: ${EXCEPTION_LABEL}`);
    await expect(dialog.getByRole("button", { name: /^Guardar/ })).toHaveCount(0);
    await expect(dialog.getByLabel("Mes del coste fijo")).toHaveCount(0);
  });
});

test.describe("the target margin of a flight, before the real closing freezes it", () => {
  test("a campaign target shows its source, «Bajo objetivo» and the margin before the platform cost, as the API decided them", async ({ operationsSession: page, api }) => {
    const unset = await readMargin(api, previous);
    test.skip(!hasPendingClose(unset), FRESH_DATABASE_SKIP_REASON);
    const campaignId = costsOf(unset, TARGETED_DEMO).campaign.campaign_id;
    await setCampaignTarget(api, campaignId, CAMPAIGN_TARGET);

    const margin = await readMargin(api, previous);
    const { campaign, line, flight } = costsOf(margin, TARGETED_DEMO);
    // The decision is the server's: the spec only checks that the screen says it.
    expect([flight.target_margin_pct, flight.target_margin_source, flight.target_check]).toEqual([CAMPAIGN_TARGET, "campaign", "below_target"]);
    targeted = { campaignId, flight };

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await openCampaign(page, TARGETED_DEMO, true);
    const warnings = await flightCell(flightsTable(page, campaign, line), 0, "Avisos");
    await expect(warnings).toContainText(`Objetivo ${percent(CAMPAIGN_TARGET)} · Campaña`);
    await expect(warnings).toContainText("Bajo objetivo");
    await expect(warnings).toContainText(`Margen sin coste de plataforma ${money(flight.margin_before_platform_cost)} · ${percent(flight.margin_before_platform_cost_pct)}`);
    // «provisional» is said while the API says the flight is: the screen adds nothing of its own.
    await expect(provisionalLegend(warnings)).toHaveCount(flight.provisional ? 1 : 0);
  });
});

test.describe("the real closing", () => {
  test.skip(isFirstOfMonth, "Today (Madrid) is the first of the month: the closing depends on flights that ended yesterday.");

  test("freezes the rates, closes what the API counts and changes no amount", async ({ operationsSession: page, api }) => {
    const before = await readMargin(api, previous);
    test.skip(!hasPendingClose(before), FRESH_DATABASE_SKIP_REASON);
    const closing = flightsOf(before).filter((flight) => flight.state === "pending_close").length;
    await reviewMonth(api, previous);

    await page.goto("/margin");
    await chooseMonth(page, previous);
    await page.getByRole("button", { name: "Cerrar mes" }).click();
    const dialog = page.getByRole("dialog", { name: `Cerrar ${monthOfYear(previous)}` });
    await expect(dialog).toContainText("congela todas las cifras de cada flight terminado y la entrega con que se calcularon");
    await expect(dialog).toContainText("solo activa el aviso «Cambió tras el cierre»");
    await expect(dialog).toContainText("no se puede deshacer");
    await expect(dialog).toContainText("de todas las campañas del mes");
    await dialog.getByRole("button", { name: "Confirmar cierre" }).click();

    await expect(page.getByText(closedFlightsMessage(closing, previous))).toBeVisible();
    const after = await readMargin(api, previous);
    expect(flightsOf(after).every((flight) => flight.state === "closed"), "every flight is closed in the API").toBe(true);
    await openAllCards(page, after);
    await expectStates(page, after);
    expect(amountsByFlight(after)).toEqual(amountsByFlight(before));
    closedAndKept = { before, closedFlights: flightsOf(after).length };
  });

  test("is idempotent: the button is off and a second closing changes nothing", async ({ operationsSession: page, api }) => {
    test.skip(closedAndKept === null, "El cierre real no se ha ejecutado en esta pasada, así que no hay nada que repetir.");
    const kept = closedAndKept as NonNullable<typeof closedAndKept>;
    const before = await readMargin(api, previous);

    await page.goto("/margin");
    await chooseMonth(page, previous);
    const button = page.getByRole("button", { name: "Cerrar mes" });
    await expect(button).toBeDisabled();
    await expect(button).toHaveAccessibleDescription(NOTHING_TO_CLOSE);

    const again = await api.post("margin/closings", { data: previous });
    expect(again.ok()).toBe(true);
    expect(((await again.json()) as { closed: number }).closed).toBe(0);
    const after = await readMargin(api, previous);
    expect(flightsOf(after).filter((flight) => flight.state === "closed")).toHaveLength(kept.closedFlights);
    expect(amountsByFlight(after)).toEqual(amountsByFlight(before));
    expect(amountsByFlight(after)).toEqual(amountsByFlight(kept.before));
  });
});

test.describe("the costs, read frozen after the real closing", () => {
  test("the closing froze the fixed cost, the exception and the extra cost, and a fixed cost of the month is refused", async ({ operationsSession: page, api }) => {
    test.skip(closedAndKept === null || costed === null, "El cierre real o los costes no se ejecutaron en esta pasada.");
    const name = costed as string;
    const margin = await readMargin(api, previous);
    const { campaign, line, flight } = costsOf(margin, name);
    expect([flight.state, flight.fixed_cost, flight.rates.rebate_step]).toEqual(["closed", "1000.00", 0]);
    expect(flight.rates.rebate_exception?.counts_towards_counter).toBe(false);
    if (extraOnDemo !== null) {
      const demo = costsOf(margin, extraOnDemo.name).flight;
      expect([demo.state, demo.extra_cost]).toEqual(["closed", extraOnDemo.expected]);
    }

    await page.goto("/margin");
    await chooseMonth(page, previous);
    const card = await openCampaign(page, name, true);
    const table = flightsTable(page, campaign, line);
    await expect(await flightCell(table, 0, "Estado")).toContainText("Cerrado");
    await expect(await flightCell(table, 0, "Coste fijo")).toHaveText(money("1000.00"));
    await expect(await flightCell(table, 0, "Rebate")).toHaveText(`${money(flight.rebate)} ${EXCEPTION_LABEL}`);

    await card.getByRole("button", { name: "Costes de la campaña" }).click();
    const dialog = page.getByRole("dialog", { name: "Costes de la campaña" });
    await dialog.getByLabel("Mes del coste fijo").selectOption(monthOfYear(previous));
    await dialog.getByLabel("Importe (€)").fill("1200,00");
    await dialog.getByLabel("Concepto del coste fijo").fill("Producción E2E, segunda parte");
    await dialog.getByRole("button", { name: "Guardar coste fijo" }).click();
    await expect(dialog.getByRole("alert")).toHaveText("El mes ya está cerrado: su coste fijo no se puede cambiar.");
    expect(costsOf(await readMargin(api, previous), name).flight.fixed_cost).toBe("1000.00");
  });
});

test.describe("the target margin, read frozen after the real closing", () => {
  test("the closing froze the target, its source and the check, and a later change of the campaign target does not move them", async ({ operationsSession: page, api }) => {
    test.skip(closedAndKept === null || targeted === null, "El cierre real o el objetivo no se ejecutaron en esta pasada.");
    const { campaignId } = targeted as NonNullable<typeof targeted>;
    const frozen = costsOf(await readMargin(api, previous), TARGETED_DEMO);
    expect([frozen.flight.state, frozen.flight.target_margin_pct, frozen.flight.target_margin_source, frozen.flight.target_check, frozen.flight.provisional])
      .toEqual(["closed", CAMPAIGN_TARGET, "campaign", "below_target", false]);

    try {
      await setCampaignTarget(api, campaignId, "10.00");
      const after = costsOf(await readMargin(api, previous), TARGETED_DEMO);
      expect(after.flight, "a closed flight keeps the target it was closed with").toEqual(frozen.flight);

      await page.goto("/margin");
      await chooseMonth(page, previous);
      await openCampaign(page, TARGETED_DEMO, true);
      const warnings = await flightCell(flightsTable(page, frozen.campaign, frozen.line), 0, "Avisos");
      await expect(warnings).toContainText(`Objetivo ${percent(CAMPAIGN_TARGET)} · Campaña`);
      await expect(warnings).toContainText("Bajo objetivo");
      await expect(provisionalLegend(warnings)).toHaveCount(0);
      await expect(warnings).not.toContainText(percent("10.00"));
    } finally {
      await setCampaignTarget(api, campaignId, null);
    }
  });
});
