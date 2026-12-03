import { registerCampaign } from "../support/campaigns";
import { apiAs, expect, signInAs, test } from "../support/fixtures";
import {
  campaignCard, chooseMonth, currentMonth, flightCell, flightsTable, isoDate, lastDayOf, madridToday, money, openCampaign, percent, readMargin,
  type CampaignMargin, type FlightMargin, type LineMargin,
} from "../support/margin";
import {
  applied, block, DIALOG_TITLE, historyOf, inForce, keysOf, MONEY_WORDS, provisionalLegend, readStatus, rememberDialog, saveValue, setCampaignTarget,
  TARGET_MARGIN_WORDS, TARGETS_TITLE, targetsLink,
} from "../support/targets";
import type { APIRequestContext, Locator, Page } from "@playwright/test";

// desk-alerts. These specs run after every other file (one worker, files in alphabetical order) and close nothing: the
// real closing and the frozen target are read in margin.spec.ts, whose order they depend on. Each case takes back what
// it changed, because the settings are append-only and the next one starts from what this one left.

const DEAL_DEMO = "DEMO-MARGEN-DEAL";
const RUNNING_DEMO = "DEMO-MARGEN-CURSO";
const API_DEFAULTS = "targets/defaults";

interface Defaults {
  thresholds: { format_kind: string; metric: string; in_force: { value: string | null } | null }[];
}

const dialogOf = (page: Page): Locator => page.getByRole("dialog", { name: DIALOG_TITLE });

async function campaignOf(api: APIRequestContext, name: string): Promise<{ campaign: CampaignMargin; line: LineMargin; flight: FlightMargin }> {
  // The current month: a running campaign started before it also has the flights of earlier months, closed.
  const margin = await readMargin(api, currentMonth());
  const campaign = margin.campaigns.find((candidate) => candidate.name === name);
  expect(campaign, `${name} in GET /api/margin: run reset-data.sh`).toBeDefined();
  const line = (campaign as CampaignMargin).lines[0] as LineMargin;
  return { campaign: campaign as CampaignMargin, line, flight: line.flights[0] as FlightMargin };
}

test.describe("operations on «Objetivos y umbrales»", () => {
  test("changes a default and reads its history with the author's name and the value it replaced", async ({ operationsSession: page, api }) => {
    const before = (await (await api.get(API_DEFAULTS)).json()) as Defaults;
    const original = before.thresholds.find((entry) => entry.format_kind === "video" && entry.metric === "vtr")?.in_force?.value ?? null;
    expect(original, "a default video VTR: run reset-data.sh").not.toBeNull();
    const replaced = original as string;
    const changed = replaced === "61.00" ? "62.00" : "61.00";

    try {
      await page.goto("/targets");
      await expect(page.getByRole("heading", { level: 1, name: TARGETS_TITLE })).toBeVisible();
      const vtr = block(page, "Umbral por defecto · Vídeo · VTR");
      await expect(inForce(vtr)).toHaveText(`En vigor: ${percent(replaced)}`);

      await saveValue(vtr, changed);

      await expect(inForce(vtr)).toHaveText(`En vigor: ${percent(changed)}`);
      const history = historyOf(vtr);
      await expect(history.first()).toContainText(`${percent(changed)} · E2E operations`);
      await expect(history.first()).toContainText("En vigor");
      await expect(history.nth(1)).toContainText(percent(replaced));
      await expect(history.nth(1)).not.toContainText("En vigor");

      const after = (await (await api.get(API_DEFAULTS)).json()) as Defaults;
      expect(after.thresholds.find((entry) => entry.format_kind === "video" && entry.metric === "vtr")?.in_force?.value).toBe(changed);
    } finally {
      const restore = await api.post("targets/defaults/quality-thresholds", { data: { format_kind: "video", metric: "vtr", threshold_pct: replaced } });
      expect(restore.status(), "the default is put back").toBe(201);
    }
  });

  test("opens, from the selector, a campaign that has not started and sets a threshold on its line, without closing the dialog", async ({ operationsSession: page, api }) => {
    const today = madridToday();
    const next = today.month === 12 ? { year: today.year + 1, month: 1 } : { year: today.year, month: today.month + 1 };
    const name = `E2E-OBJETIVOS-${Date.now()}`;
    const campaignId = await registerCampaign(api, {
      name,
      start: isoDate(next.year, next.month, 1),
      end: isoDate(next.year, next.month, lastDayOf(next)),
      orderReceivedOn: isoDate(today.year, today.month, today.day),
      channelName: "Directo",
    });

    await page.goto("/targets");
    await page.getByLabel("Campaña", { exact: true }).selectOption({ label: name });
    await page.getByRole("button", { name: "Abrir objetivos y avisos" }).click();
    const dialog = dialogOf(page);
    await expect(dialog).toBeVisible();
    const remembered = await rememberDialog(dialog);

    // Before any value of its own, the line takes the default, and says so.
    const threshold = block(dialog, "Umbral de la línea 1 · CTR");
    await expect(applied(threshold)).toHaveText(/ · Por defecto$/);

    await saveValue(threshold, "0.50");

    await expect(applied(threshold)).toHaveText(`Valor aplicado: ${percent("0.50")} · Línea`);
    await expect(historyOf(threshold).first()).toContainText(`${percent("0.50")} · E2E operations`);
    expect(await remembered.stillOpen(), "the dialog is still the one that was open").toBe(true);

    const values = (await (await api.get(`targets/campaigns/${campaignId}`)).json()) as {
      lines: { thresholds: { metric: string; resolved: { value: string; source: string } | null }[] }[];
    };
    expect(values.lines[0]?.thresholds.find((entry) => entry.metric === "ctr")?.resolved).toEqual({ value: "0.50", source: "line" });
    // Not started: it is on neither the margin nor the daily status of today.
    expect((await readMargin(api)).campaigns.some((campaign) => campaign.name === name)).toBe(false);
    expect((await readStatus(api)).some((row) => row.campaign.name === name)).toBe(false);
  });
});

test.describe("the dialog of a campaign, opened from «Margen»", () => {
  test("sets a campaign target and a line target with their source, takes the line back to the inherited value and marks the measurement, and stays open", async ({ operationsSession: page, api }) => {
    const { campaign } = await campaignOf(api, RUNNING_DEMO);
    const campaignId = campaign.campaign_id;

    try {
      await page.goto("/margin");
      // The month of the flight read from the API: «Todos» would list the closed flights of earlier months first.
      await chooseMonth(page, currentMonth());
      // The card and its line stay open while the margin is read again behind the dialog.
      await openCampaign(page, RUNNING_DEMO, true);
      await campaignCard(page, RUNNING_DEMO).getByRole("button", { name: DIALOG_TITLE }).click();
      const dialog = dialogOf(page);
      await expect(dialog).toBeVisible();
      const remembered = await rememberDialog(dialog);

      const campaignTarget = block(dialog, "Margen objetivo de la campaña");
      const lineTarget = block(dialog, "Margen objetivo de la línea 1");
      await expect(lineTarget.getByText("Sin valor aplicado")).toBeVisible();

      await saveValue(campaignTarget, "35.00");
      await expect(inForce(campaignTarget)).toHaveText(`En vigor: ${percent("35.00")}`);
      await expect(applied(lineTarget)).toHaveText(`Valor aplicado: ${percent("35.00")} · Campaña`);

      await saveValue(lineTarget, "30.00");
      await expect(applied(lineTarget)).toHaveText(`Valor aplicado: ${percent("30.00")} · Línea`);
      await expect(historyOf(lineTarget).first()).toContainText(`${percent("30.00")} · E2E operations`);

      await lineTarget.getByRole("button", { name: "Volver al valor heredado", exact: true }).click();
      await expect(applied(lineTarget)).toHaveText(`Valor aplicado: ${percent("35.00")} · Campaña`);
      await expect(historyOf(lineTarget).first()).toContainText("Volver al valor heredado");

      const measurement = block(dialog, "Medición");
      await expect(measurement).toContainText("No es una campaña de medición");
      await measurement.getByRole("button", { name: "Marcar como campaña de medición" }).click();
      await expect(measurement).toContainText("Es una campaña de medición");
      await expect(historyOf(measurement).first()).toContainText("Marcada · E2E operations");

      expect(await remembered.stillOpen(), "the dialog never closed while it saved").toBe(true);
      await dialog.getByRole("button", { name: "Cerrar", exact: true }).click();
      await expect(dialog).toHaveCount(0);

      // The margin was read again behind the dialog: the campaign and its flight say «Medición», the flight no warning.
      const { campaign: measured, line, flight } = await campaignOf(api, RUNNING_DEMO);
      expect(flight.target_check).toBe("measurement_campaign");
      await expect(campaignCard(page, RUNNING_DEMO).locator(":scope > summary")).toContainText("Medición");
      const warnings = await flightCell(flightsTable(page, measured, line), 0, "Avisos");
      await expect(warnings).toContainText("Medición");
      await expect(warnings).not.toContainText("Bajo objetivo");

      await campaignCard(page, RUNNING_DEMO).getByRole("button", { name: DIALOG_TITLE }).click();
      await dialogOf(page).getByRole("button", { name: "Quitar la marca de medición" }).click();
      await expect(block(dialogOf(page), "Medición")).toContainText("No es una campaña de medición");
    } finally {
      await setMeasurement(api, campaignId, false);
      await setCampaignTarget(api, campaignId, null);
    }
  });
});

async function setMeasurement(api: APIRequestContext, campaignId: number, measurement: boolean): Promise<void> {
  const response = await api.post(`targets/campaigns/${campaignId}/measurement`, { data: { measurement } });
  expect(response.status(), "the measurement flag is put back").toBe(201);
}

test.describe("the target margin on «Margen»", () => {
  test("a running flight under its target says its target and source, «Bajo objetivo» with «provisional» and the margin without the platform cost", async ({ operationsSession: page, api }) => {
    const { campaign } = await campaignOf(api, RUNNING_DEMO);
    try {
      await setCampaignTarget(api, campaign.campaign_id, "95.00");
      const { campaign: reread, line, flight } = await campaignOf(api, RUNNING_DEMO);
      expect([flight.target_margin_pct, flight.target_margin_source, flight.target_check, flight.provisional])
        .toEqual(["95.00", "campaign", "below_target", true]);

      await page.goto("/margin");
      await chooseMonth(page, currentMonth());
      await openCampaign(page, RUNNING_DEMO, true);
      const warnings = await flightCell(flightsTable(page, reread, line), 0, "Avisos");
      await expect(warnings).toContainText(`Objetivo ${percent("95.00")} · Campaña`);
      await expect(warnings).toContainText("Bajo objetivo");
      await expect(provisionalLegend(warnings)).toHaveCount(1);
      await expect(warnings).toContainText(`Margen sin coste de plataforma ${money(flight.margin_before_platform_cost)} · ${percent(flight.margin_before_platform_cost_pct)}`);
      // The campaign summary counts it, with the same «provisional».
      await expect(campaignCard(page, RUNNING_DEMO).locator(":scope > summary")).toContainText("Bajo objetivo: 1 flight · provisional");
    } finally {
      await setCampaignTarget(api, campaign.campaign_id, null);
    }
  });
});

test.describe("the quality warning of the daily status", () => {
  for (const user of ["operations", "trading"] as const) {
    test(`${user} reads the CTR of the Deal demo under its default threshold${user === "trading" ? ", without any figure of money" : ""}`, async ({ page }) => {
      const as = await apiAs(user);
      let rows;
      try {
        rows = await readStatus(as);
      } finally {
        await as.dispose();
      }
      const deal = rows.find((row) => row.campaign.name === DEAL_DEMO);
      expect(deal, `${DEAL_DEMO} in GET /api/campaign-status: run reset-data.sh`).toBeDefined();
      const ctr = (deal as NonNullable<typeof deal>).quality_checks.find((check) => check.metric === "ctr");
      expect([ctr?.status, ctr?.threshold_source]).toEqual(["below_threshold", "default"]);
      const check = ctr as NonNullable<typeof ctr>;

      await signInAs(page, user);
      await page.goto("/status");
      const row = page.getByRole("table", { name: "Estado de las campañas" }).getByRole("row").filter({ hasText: DEAL_DEMO });
      await expect(row.getByRole("listitem").filter({ hasText: `CTR ${percent(check.value_pct)} < ${percent(check.threshold_pct)} · por defecto` })).toBeVisible();

      if (user === "trading") {
        const words = [...keysOf(rows)].filter((key) => [...MONEY_WORDS, ...TARGET_MARGIN_WORDS].some((word) => key.includes(word)));
        expect(words, "keys of the daily status that name money or a target margin").toEqual([]);
        await expect(page.locator("main")).not.toContainText("€");
      }
    });
  }
});

test.describe("finance on «Objetivos y umbrales»", () => {
  test("reads the screen and the dialog, from the selector and from «Margen», without any form", async ({ page, api }) => {
    const { campaign } = await campaignOf(api, RUNNING_DEMO);
    await signInAs(page, "finance");
    const navigation = page.getByRole("navigation", { name: "Principal" });
    await page.goto("/status");
    await navigation.getByRole("link", { name: TARGETS_TITLE }).click();

    await expect(page.getByRole("heading", { level: 1, name: TARGETS_TITLE })).toBeVisible();
    await expect(inForce(block(page, "Umbral por defecto · Vídeo · VTR"))).toBeVisible();
    await expect(page.getByRole("textbox")).toHaveCount(0);
    await expect(page.getByRole("button", { name: /^(Guardar|Volver al valor heredado)$/ })).toHaveCount(0);

    await page.getByLabel("Campaña", { exact: true }).selectOption({ label: RUNNING_DEMO });
    await page.getByRole("button", { name: "Abrir objetivos y avisos" }).click();
    await expectReadOnlyDialog(dialogOf(page));
    await dialogOf(page).getByRole("button", { name: "Cerrar", exact: true }).click();

    await navigation.getByRole("link", { name: "Margen" }).click();
    await openCampaign(page, campaign.name);
    await campaignCard(page, campaign.name).getByRole("button", { name: DIALOG_TITLE }).click();
    await expectReadOnlyDialog(dialogOf(page));
  });
});

async function expectReadOnlyDialog(dialog: Locator): Promise<void> {
  await expect(dialog).toBeVisible();
  await expect(block(dialog, "Margen objetivo de la campaña")).toBeVisible();
  await expect(block(dialog, "Medición")).toBeVisible();
  await expect(dialog.getByRole("textbox")).toHaveCount(0);
  await expect(dialog.getByRole("button", { name: /Guardar|Volver al valor heredado|Marcar como campaña|Quitar la marca/ })).toHaveCount(0);
}

test.describe("business and trading on «Objetivos y umbrales»", () => {
  for (const user of ["business", "trading"] as const) {
    test(`${user} has no link and gets «Acceso denegado» on the screen`, async ({ page }) => {
      await signInAs(page, user);
      await page.goto("/status");
      await expect(page.getByRole("navigation", { name: "Principal" })).toBeVisible();
      await expect(targetsLink(page)).toHaveCount(0);

      await page.goto("/targets");
      await expect(page.getByRole("heading", { name: "Acceso denegado" })).toBeVisible();
      await expect(page.getByRole("textbox")).toHaveCount(0);
    });
  }
});
