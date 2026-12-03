import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { render, screen, within } from "@testing-library/react";

import StatusPage from "@/app/(authenticated)/status/page";
import { StatusTable } from "@/features/status/StatusTable";
import type { CampaignStatusRow } from "@/lib/api/status";
import { installRoutes, plain, renderAuthenticated, reply } from "../../../helpers/api-pages";
import { NO_QUALITY, qualityCheck } from "../../../helpers/status-data";

vi.mock("@/lib/auth/user-manager", () => ({
  getUserManager: () => ({
    getUser: vi.fn().mockResolvedValue({ access_token: "token", expired: false }),
    removeUser: vi.fn(),
  }),
}));

function row(overrides: Partial<CampaignStatusRow> = {}): CampaignStatusRow {
  return {
    campaign: { id: 1, name: "Campaña A" },
    agency: { id: 1, name: "Agencia M" },
    line_number: 1,
    flight: { id: 70, campaign_period_id: 7, year: 2026, month: 8, start: "2026-08-01", end: "2026-08-31" },
    contracted_impressions: 31000,
    carryover: 0,
    delivery_target: 31000,
    delivery_metric: "impressions",
    delivered: "12000.0000",
    delivered_impressions: 12000,
    delivery_ratio: 0.387,
    pacing: { expected_impressions: 15000.4, deviation: -0.2, days_remaining: 20, status: "under_delivering" },
    pacing_flag: false,
    missing_data_flag: false,
    volume_commitment: "committed",
    ...NO_QUALITY,
    ...overrides,
  };
}

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

function avisos(index = 0): HTMLElement {
  const table = screen.getByRole("table", { name: "Estado de las campañas" });
  const headers = within(table).getAllByRole("columnheader").map((header) => plain(header));
  const cells = within(within(table).getAllByRole("row")[index + 1]!).getAllByRole("cell");
  return cells[headers.indexOf("Avisos")]!;
}

describe("the quality checks on the status table", () => {
  it("shows a CTR below its threshold as a warning, with its value, its threshold and its source", () => {
    render(<StatusTable rows={[row({
      quality_flag: true,
      quality_checks: [qualityCheck({ value_pct: "0.35", threshold_pct: "0.40", threshold_source: "campaign" })],
    })]} />);

    const chip = within(avisos()).getByText("CTR 0,35 % < 0,40 % · campaña");
    expect(chip).toHaveClass("tag-warning");
  });

  it.each([
    ["line", "línea"],
    ["campaign", "campaña"],
    ["default", "por defecto"],
  ] as const)("names the source %s as «%s»", (source, label) => {
    render(<StatusTable rows={[row({
      quality_flag: true, quality_checks: [qualityCheck({ threshold_source: source })],
    })]} />);

    expect(within(avisos()).getByText(`CTR 0,35 % < 0,40 % · ${label}`)).toBeInTheDocument();
  });

  it("shows a check that is met without a warning", () => {
    render(<StatusTable rows={[row({
      quality_checks: [qualityCheck({
        metric: "viewability", status: "met", value_pct: "70.00", threshold_pct: "65.00", denominator: 100000,
      })],
    })]} />);

    const chip = within(avisos()).getByText("Visibilidad 70,00 % ≥ 65,00 % · por defecto");
    expect(chip).not.toHaveClass("tag-warning");
  });

  it("says «volumen insuficiente» with the denominator out of 5.000 and no warning", () => {
    render(<StatusTable rows={[row({
      quality_checks: [qualityCheck({ metric: "vtr", status: "insufficient_volume", value_pct: null, denominator: 3200 })],
    })]} />);

    const chip = within(avisos()).getByText("VTR: volumen insuficiente (3.200 de 5.000)");
    expect(chip).not.toHaveClass("tag-warning");
  });

  it("says «sin datos de medición» for a viewability without measurement data, with no warning", () => {
    render(<StatusTable rows={[row({
      quality_checks: [qualityCheck({ metric: "viewability", status: "no_measurement_data", value_pct: null, denominator: 0 })],
    })]} />);

    const chip = within(avisos()).getByText("Visibilidad: sin datos de medición");
    expect(chip).not.toHaveClass("tag-warning");
  });

  it("labels a measurement campaign «Medición» and shows no quality warning", () => {
    render(<StatusTable rows={[row({ measurement_campaign: true })]} />);

    expect(within(avisos()).getByText("Medición")).toBeInTheDocument();
    expect(within(avisos()).queryByText(/<|≥|volumen insuficiente|sin datos de medición/)).not.toBeInTheDocument();
  });

  it("puts one label per check in the Avisos cell, beside the other flags, and adds no column", () => {
    render(<StatusTable rows={[row({
      pacing_flag: true,
      quality_flag: true,
      quality_checks: [
        qualityCheck(),
        qualityCheck({ metric: "viewability", status: "met", value_pct: "70.00", threshold_pct: "65.00" }),
      ],
    })]} />);

    const cell = avisos();
    expect(within(cell).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      "Desviación de ritmo", "CTR 0,35 % < 0,40 % · por defecto", "Visibilidad 70,00 % ≥ 65,00 % · por defecto",
    ]);
    const headers = within(screen.getByRole("table", { name: "Estado de las campañas" })).getAllByRole("columnheader").map((h) => plain(h));
    expect(headers).toEqual([
      "Campaña", "Agencia", "Línea", "Periodo", "Ventana", "Unidad", "Contratado", "Arrastre", "Objetivo de entrega",
      "Entregado", "Ratio", "Esperado", "Desviación", "Días restantes", "Avisos",
    ]);
  });

  it("still shows a dash when a row has no flag and no check", () => {
    render(<StatusTable rows={[row()]} />);

    expect(plain(avisos())).toBe("—");
  });

  it("shows the strings of the API and compares nothing: the status decides the sign", () => {
    render(<StatusTable rows={[row({
      quality_flag: true,
      quality_checks: [
        qualityCheck({ status: "below_threshold", value_pct: "0.50", threshold_pct: "0.40" }),
        qualityCheck({ metric: "viewability", status: "met", value_pct: "10.00", threshold_pct: "65.00" }),
      ],
    })]} />);

    expect(within(avisos()).getByText("CTR 0,50 % < 0,40 % · por defecto")).toBeInTheDocument();
    expect(within(avisos()).getByText("Visibilidad 10,00 % ≥ 65,00 % · por defecto")).toBeInTheDocument();
  });

  it("keeps the order the server sent, even when the rows with a warning are not first", () => {
    render(<StatusTable rows={[
      row({ campaign: { id: 1, name: "Sin aviso" } }),
      row({ campaign: { id: 2, name: "Con aviso" }, quality_flag: true, quality_checks: [qualityCheck()] }),
    ]} />);

    const table = screen.getByRole("table", { name: "Estado de las campañas" });
    const names = within(table).getAllByRole("row").slice(1).map((r) => plain(within(r).getAllByRole("cell")[0]!));
    expect(names).toEqual(["Sin aviso", "Con aviso"]);
  });
});

describe("the quality checks on the status page", () => {
  it("shows trading its quality checks and the measurement label, with no amount", async () => {
    installRoutes({
      "GET /campaign-status": () => reply(200, [
        row({ campaign: { id: 1, name: "Con aviso" }, quality_flag: true, quality_checks: [qualityCheck()] }),
        row({ campaign: { id: 2, name: "De medición" }, measurement_campaign: true }),
      ]),
    });

    renderAuthenticated(<StatusPage />, { roles: ["trading"] });

    expect(await screen.findByText("CTR 0,35 % < 0,40 % · por defecto")).toBeInTheDocument();
    expect(screen.getByText("Medición")).toBeInTheDocument();
    expect(document.body.textContent).not.toContain("€");
  });
});
