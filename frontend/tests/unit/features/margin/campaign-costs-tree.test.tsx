import { render, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { MarginTree } from "@/features/margin/MarginTree";
import type { FlightMargin, MarginTotals } from "@/lib/api/margin";
import { campaign, deliveryChange, flight, line, margin, rates, totals } from "../../../helpers/margin-data";
import { plain } from "../../../helpers/api-pages";

const SPACE = " "; // plain() turns the no-break space of the euro amounts into a plain one

// The worked flight of finance/margin-reporting: an extra cost of 350.00 € at 0.50 € per thousand and a fixed cost
// of 500.00 €, a margin of −125.00 €. Every figure is the server's.
const COSTED_TOTALS = totals({ extra_cost: "350.00", fixed_cost: "500.00", margin: "-125.00", margin_pct: "-3.57" });
const COSTED_FLIGHT = flight({
  flight_id: 41, extra_cost: "350.00", fixed_cost: "500.00", margin: "-125.00", margin_pct: "-3.57", below_cost: true,
  rates: rates({ extra_rate: "0.500000" }),
});

function tree(flights: FlightMargin[], lineTotals: MarginTotals) {
  return margin({
    campaigns: [campaign({ name: "Alfa", lines: [line({ flights, totals: lineTotals })], totals: lineTotals })],
    totals: lineTotals,
  });
}

function table(): HTMLElement {
  return screen.getByRole("table", { name: "Flights de la línea 1 de Alfa" });
}

function headers(): string[] {
  return within(table()).getAllByRole("columnheader").map((header) => plain(header));
}

function cell(column: string, row = 0): string {
  const index = headers().indexOf(column);
  const cells = within(within(table()).getAllByRole("row")[row + 1]!).getAllByRole("cell");
  return plain(cells[index]!);
}

/** The value shown next to a figure's label in a level's summary. */
function figure(container: HTMLElement, label: string): string {
  const labelElement = within(container).getAllByText(label, { selector: ".figure-label" })[0]!;
  return plain(labelElement.nextElementSibling);
}

describe("the costs of a campaign in the margin tree", () => {
  it("adds «Coste extra» and «Coste fijo» after «Coste de plataforma» on a line that carries a cost", () => {
    render(<MarginTree margin={tree([COSTED_FLIGHT], COSTED_TOTALS)} canEditCosts={false} onCostsChanged={() => {}} />);

    const columns = headers();
    const platform = columns.indexOf("Coste de plataforma");
    expect(columns.slice(platform, platform + 4)).toEqual(["Coste de plataforma", "Coste extra", "Coste fijo", "Margen"]);
    expect(cell("Coste extra")).toBe(`350,00${SPACE}€`);
    expect(cell("Coste fijo")).toBe(`500,00${SPACE}€`);
    expect(cell("Margen")).toBe(`-125,00${SPACE}€`);
  });

  it("keeps the table of a line without costs as it was: no column for them", () => {
    render(<MarginTree margin={tree([flight()], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    expect(headers()).not.toContain("Coste extra");
    expect(headers()).not.toContain("Coste fijo");
  });

  it("shows both costs in the summary of the period, the campaign and the line, with or without them", () => {
    render(<MarginTree margin={tree([COSTED_FLIGHT], COSTED_TOTALS)} canEditCosts={false} onCostsChanged={() => {}} />);

    const period = screen.getByRole("region", { name: "Totales del periodo" });
    expect(figure(period, "Coste extra")).toBe(`350,00${SPACE}€`);
    expect(figure(period, "Coste fijo")).toBe(`500,00${SPACE}€`);
    const campaignLevel = screen.getByRole("group", { name: "Campaña Alfa" });
    expect(figure(campaignLevel, "Coste fijo")).toBe(`500,00${SPACE}€`);
    const lineLevel = screen.getByRole("group", { name: "Línea 1 de Alfa" });
    expect(figure(lineLevel, "Coste extra")).toBe(`350,00${SPACE}€`);
  });

  it("shows zeros in the summaries of a campaign without costs", () => {
    render(<MarginTree margin={tree([flight()], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    const period = screen.getByRole("region", { name: "Totales del periodo" });
    expect(figure(period, "Coste extra")).toBe(`0,00${SPACE}€`);
    expect(figure(period, "Coste fijo")).toBe(`0,00${SPACE}€`);
  });

  it("names the exception that priced a flight beside its rebate: «Tasa fija 5 %, no suma al contador»", () => {
    const exempted = flight({
      rebate: "175.00",
      rates: rates({ rebate_step: 0, rebate_exception: { mode: "fixed_rate", rate: "0.050000", counts_towards_counter: false } }),
    });

    render(<MarginTree margin={tree([exempted], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    expect(cell("Rebate")).toBe(`175,00${SPACE}€ Tasa fija 5${SPACE}%, no suma al contador`);
  });

  it("names a campaign without rebate, and says nothing more when it still adds to the counter", () => {
    const exempted = flight({
      rebate: "0.00",
      rates: rates({ rebate_step: 0, rebate_exception: { mode: "none", rate: null, counts_towards_counter: true } }),
    });

    render(<MarginTree margin={tree([exempted], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    expect(cell("Rebate")).toBe(`0,00${SPACE}€ Sin extraprima`);
  });

  it("names no exception on a flight the ladder priced", () => {
    render(<MarginTree margin={tree([flight()], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    expect(cell("Rebate")).toBe(`907,75${SPACE}€`);
  });

  it("lists the difference of the extra cost in «Cambió tras el cierre» of a flight closed with an extra rate", () => {
    const changed = flight({
      ...COSTED_FLIGHT, delivery_changed: true,
      delivery_change: deliveryChange({ extra_cost_difference: "250.00", current_margin: "-675.00", margin_difference: "-550.00" }),
    });

    render(<MarginTree margin={tree([changed], COSTED_TOTALS)} canEditCosts={false} onCostsChanged={() => {}} />);

    expect(cell("Avisos")).toContain(`Diferencia de coste extra 250,00${SPACE}€`);
  });

  it("offers «Costes de la campaña» on each campaign", () => {
    render(<MarginTree margin={tree([flight()], totals())} canEditCosts={false} onCostsChanged={() => {}} />);

    const campaignLevel = screen.getByRole("group", { name: "Campaña Alfa" });
    expect(within(campaignLevel).getByRole("button", { name: "Costes de la campaña" })).toBeInTheDocument();
  });
});
