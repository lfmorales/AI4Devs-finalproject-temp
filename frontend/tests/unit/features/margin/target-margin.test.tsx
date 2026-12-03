import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarginTree } from "@/features/margin/MarginTree";
import { campaign, flight, line, margin, totals } from "../../../helpers/margin-data";
import { plain } from "../../../helpers/api-pages";

const SPACE = " "; // plain() turns the no-break space of the euro amounts into a plain one

// The worked flight as the API sends it: 10,000.00 € of revenue, 300.00 € of platform cost, 3,800.00 € of margin (38.00 %)
// against a default target of 40.00 %; its margin before the platform cost is 4,100.00 € (41.00 %).
const WORKED = {
  revenue: "10000.00", platform_cost: "300.00", margin: "3800.00", margin_pct: "38.00",
  margin_before_platform_cost: "4100.00", margin_before_platform_cost_pct: "41.00",
  target_margin_pct: "40.00", target_margin_source: "default", target_check: "below_target",
} as const;

function show(flightOverrides: Parameters<typeof flight>[0] = {}, campaignOverrides: Parameters<typeof campaign>[0] = {}) {
  const only = flight({ ...WORKED, ...flightOverrides });
  const response = margin({
    campaigns: [campaign({
      name: "Alfa", lines: [line({ campaign_line_id: 10, line_number: 1, flights: [only] })], ...campaignOverrides,
    })],
  });
  return render(<MarginTree margin={response} />);
}

function flightsTable() {
  return screen.getByRole("table", { name: "Flights de la línea 1 de Alfa" });
}

function headersOf(table: HTMLElement): string[] {
  return within(table).getAllByRole("columnheader").map((h) => plain(h));
}

function warnings(): HTMLElement {
  const table = flightsTable();
  return within(within(table).getAllByRole("row")[1]!).getAllByRole("cell")[headersOf(table).indexOf("Avisos")]!;
}

function figure(container: HTMLElement, label: string): string | null {
  const labels = within(container).queryAllByText(label, { selector: ".figure-label" });
  if (labels.length === 0) return null;
  return plain(labels[0]!.parentElement!.querySelector(".figure-value"));
}

describe("the target margin of a flight", () => {
  it("shows «Objetivo 40,00 % · Por defecto» and «Bajo objetivo» marked provisional on a running flight", () => {
    show({ state: "running", provisional: true });

    const cell = warnings();
    expect(within(cell).getByText("Objetivo 40,00 % · Por defecto")).toBeInTheDocument();
    expect(within(cell).getByText("Bajo objetivo")).toHaveClass("tag-warning");
    expect(within(cell).getByText("provisional")).toBeInTheDocument();
  });

  it("shows «Bajo objetivo» on a closed flight with no provisional mark", () => {
    show({ state: "closed", provisional: false });

    expect(within(warnings()).getByText("Bajo objetivo")).toBeInTheDocument();
    expect(within(warnings()).queryByText("provisional")).not.toBeInTheDocument();
  });

  it("shows «Margen sin coste de plataforma» 4.100,00 € and 41,00 % beside the margin", () => {
    show();

    expect(within(warnings()).getByText(`Margen sin coste de plataforma 4.100,00${SPACE}€ · 41,00${SPACE}%`)).toBeInTheDocument();
  });

  it.each([
    ["line", "Línea"],
    ["campaign", "Campaña"],
    ["default", "Por defecto"],
  ] as const)("names the source %s as «%s»", (source, label) => {
    show({ target_margin_source: source });

    expect(within(warnings()).getByText(`Objetivo 40,00${SPACE}% · ${label}`)).toBeInTheDocument();
  });

  it("shows no «Bajo objetivo» on a flight on its target", () => {
    show({ target_check: "on_target", margin_pct: "41.00" });

    expect(within(warnings()).getByText("Objetivo 40,00 % · Por defecto")).toBeInTheDocument();
    expect(within(warnings()).queryByText("Bajo objetivo")).not.toBeInTheDocument();
  });

  it.each([
    ["no_target", "Sin objetivo", { target_margin_pct: null, target_margin_source: null }],
    ["no_revenue", "Sin ingreso", {}],
    ["insufficient_volume", "Volumen insuficiente", {}],
  ] as const)("says «%s» in Spanish when a flight is not evaluated: «%s», and no «Bajo objetivo»", (check, label, extra) => {
    show({ target_check: check, ...extra });

    expect(within(warnings()).getByText(label)).toBeInTheDocument();
    expect(within(warnings()).queryByText("Bajo objetivo")).not.toBeInTheDocument();
  });

  it("keeps showing the target of a flight that is not evaluated for its revenue or its volume", () => {
    show({ target_check: "no_revenue" });

    expect(within(warnings()).getByText("Objetivo 40,00 % · Por defecto")).toBeInTheDocument();
  });

  it("labels a flight of a measurement campaign «Medición» and shows no «Bajo objetivo» on it", () => {
    show({ target_check: "measurement_campaign" }, { measurement_campaign: true });

    expect(within(warnings()).getByText("Medición")).toBeInTheDocument();
    expect(within(warnings()).queryByText("Bajo objetivo")).not.toBeInTheDocument();
  });

  it("shows what the API says and compares nothing: a flight above its target flagged by the server stays flagged", () => {
    show({ margin_pct: "45.00", target_margin_pct: "40.00", target_check: "below_target" });

    expect(within(warnings()).getByText("Bajo objetivo")).toBeInTheDocument();
  });

  it("adds no column to the table of flights", () => {
    show();

    expect(headersOf(flightsTable())).toEqual([
      "Periodo", "Ventana", "Estado", "Venta contratada", "Facturable", "Coste de medios", "Rebate",
      "Coste de plataforma", "Margen", "% de margen", "Avisos", "Entrega",
    ]);
  });
});

describe("the target margin of a level", () => {
  const TARGET_TOTALS = totals({
    target_margin_pct: "38.50", evaluated_margin_pct: "37.00", target_check: "below_target",
    target_check_provisional: true, below_target_count: 1, target_evaluated_count: 3,
    margin_before_platform_cost: "5100.00", margin_before_platform_cost_pct: "42.50",
  });

  function showLevels(levelTotals = TARGET_TOTALS) {
    const response = margin({
      campaigns: [campaign({
        name: "Alfa", totals: levelTotals,
        lines: [line({ campaign_line_id: 10, line_number: 1, totals: levelTotals, flights: [flight()] })],
      })],
      totals: levelTotals,
    });
    return render(<MarginTree margin={response} />);
  }

  it.each([
    ["the period", () => screen.getByRole("region", { name: "Totales del periodo" })],
    ["the campaign", () => screen.getByRole("group", { name: "Campaña Alfa" })],
    ["the line", () => screen.getByRole("group", { name: "Línea 1 de Alfa" })],
  ])("shows on %s its weighted target, its evaluated margin, the count and the margin before the platform cost", (_, level) => {
    showLevels();

    const container = level();
    expect(figure(container, "Objetivo ponderado")).toBe(`38,50${SPACE}%`);
    expect(figure(container, "Margen evaluado")).toBe(`37,00${SPACE}%`);
    expect(figure(container, "Flights bajo objetivo")).toBe("1 de 3");
    expect(figure(container, "Margen sin coste de plataforma")).toBe(`5.100,00${SPACE}€ · 42,50${SPACE}%`);
  });

  it("marks the count below target as provisional while it includes a running flight", () => {
    showLevels();

    const tags = within(screen.getByRole("region", { name: "Totales del periodo" }));
    expect(tags.getByText("Bajo objetivo: 1 flight · provisional")).toHaveClass("tag-warning");
  });

  it("marks the count below target with no provisional mark once everything is closed", () => {
    showLevels(totals({ ...TARGET_TOTALS, target_check_provisional: false }));

    const tags = within(screen.getByRole("region", { name: "Totales del periodo" }));
    expect(tags.getByText("Bajo objetivo: 1 flight")).toBeInTheDocument();
  });

  it("shows dashes for a level where nothing was evaluated and raises no «Bajo objetivo»", () => {
    showLevels(totals({
      target_margin_pct: null, evaluated_margin_pct: null, target_check: "not_evaluated",
      below_target_count: 0, target_evaluated_count: 0,
    }));

    const period = screen.getByRole("region", { name: "Totales del periodo" });
    expect(figure(period, "Objetivo ponderado")).toBe("—");
    expect(figure(period, "Margen evaluado")).toBe("—");
    expect(figure(period, "Flights bajo objetivo")).toBe("0 de 0");
    expect(within(period).queryByText(/^Bajo objetivo:/)).not.toBeInTheDocument();
  });

  it("raises no «Bajo objetivo» tag on a level that has another warning but no flight below its target", () => {
    showLevels(totals({ ...TARGET_TOTALS, below_cost_count: 1, below_target_count: 0, target_check: "on_target" }));

    const period = screen.getByRole("region", { name: "Totales del periodo" });
    expect(within(period).getByText("Margen negativo: 1 flight")).toBeInTheDocument();
    expect(within(period).queryByText(/^Bajo objetivo:/)).not.toBeInTheDocument();
  });

  it("labels a measurement campaign «Medición» in its summary", () => {
    const response = margin({ campaigns: [campaign({ name: "Alfa", measurement_campaign: true })] });
    render(<MarginTree margin={response} />);

    expect(within(screen.getByRole("group", { name: "Campaña Alfa" })).getAllByText("Medición")[0]).toBeInTheDocument();
  });

  it("labels no campaign «Medición» when none is a measurement campaign", () => {
    render(<MarginTree margin={margin()} />);

    expect(screen.queryByText("Medición")).not.toBeInTheDocument();
  });
});
