import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import { CostsDialog } from "@/features/margin/CostsDialog";
import { installRoutes, plain, renderAuthenticated, reply, type Route } from "../../../helpers/api-pages";
import { campaignCosts, extraCostItem, fixedCostItem, rebateExceptionItem } from "../../../helpers/margin-data";

vi.mock("@/lib/auth/user-manager", () => ({
  getUserManager: () => ({
    getUser: vi.fn().mockResolvedValue({ access_token: "token", expired: false }),
    removeUser: vi.fn(),
  }),
}));

const SPACE = " ";
const HELP =
  "Solo para costes que el DSP no incluye en su propio coste, como una activación de audiencia que se paga aparte. "
  + "El coste de Adform ya incluye su comisión y los costes de datos de Equativ se muestran aparte: no los repitas aquí.";
const COSTS_PATH = "GET /margin/campaigns/1/costs";
// The months of the campaign's flights, which the fixed cost is chosen from.
const MONTHS = [{ year: 2026, month: 9 }, { year: 2026, month: 10 }, { year: 2026, month: 11 }];

// October with two fixed costs, two extra rates and a fixed rate of 5 % that does not count: as the server lists them.
const WITH_COSTS = campaignCosts({
  fixed_costs: [{
    year: 2026, month: 10, in_force: fixedCostItem({ id: 2, amount: "1200.00", concept: "Segundo" }),
    history: [fixedCostItem({ id: 2, amount: "1200.00", concept: "Segundo" }), fixedCostItem({ id: 1 })],
  }],
  extra_cost: {
    in_force: extraCostItem({ id: 2, rate_per_thousand: "0.300000" }),
    history: [extraCostItem({ id: 2, rate_per_thousand: "0.300000" }), extraCostItem({ id: 1, created_by_name: "Luis Finanzas" })],
  },
  rebate_exception: { in_force: rebateExceptionItem(), history: [rebateExceptionItem()] },
});

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

function open(canEdit: boolean, routes: Record<string, Route> = { [COSTS_PATH]: () => reply(200, WITH_COSTS) }) {
  const requests = installRoutes(routes);
  const onChanged = vi.fn();
  renderAuthenticated(
    <CostsDialog
      campaignId={1} months={MONTHS} canEdit={canEdit} onChanged={onChanged} onClose={() => {}} onBlocked={() => {}}
    />,
  );
  return { requests, onChanged };
}

function section(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

describe("«Costes de la campaña»", () => {
  it("shows the fixed cost of each month, the extra rate and the exception in force, with their histories by name", async () => {
    open(false);

    const dialog = await screen.findByRole("dialog", { name: "Costes de la campaña" });
    await within(dialog).findByText(/octubre de 2026/);
    const fixed = section("Coste fijo por mes");
    expect(plain(within(fixed).getByText(/octubre de 2026/))).toBe(`octubre de 2026: 1.200,00${SPACE}€`);
    expect(within(fixed).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      `1.200,00${SPACE}€ · Segundo · Ana Operaciones · 20/10/2026 09:30 · En vigor`,
      `1.000,00${SPACE}€ · Producción de creatividades · Ana Operaciones · 20/10/2026 09:30`,
    ]);
    const extra = section("Coste extra");
    expect(within(extra).getByText(/^En vigor:/)).toHaveTextContent(`En vigor: 0,3${SPACE}€ por mil impresiones`);
    expect(within(extra).getAllByRole("listitem")[1]).toHaveTextContent("Luis Finanzas");
    const exception = section("Excepción de extraprima");
    expect(within(exception).getByText(/^En vigor:/)).toHaveTextContent(`En vigor: Tasa fija 5${SPACE}%, no suma al contador`);
    expect(within(exception).getByRole("listitem")).toHaveTextContent("Campaña negociada aparte");
  });

  it("shows a campaign without costs as such", async () => {
    open(false, { [COSTS_PATH]: () => reply(200, campaignCosts()) });

    await screen.findByText("Sin coste fijo");
    expect(screen.getByText("Sin coste extra")).toBeInTheDocument();
    expect(screen.getByText("Sin excepción: se aplica la escala del grupo")).toBeInTheDocument();
  });

  it("offers no form to finance, which only reads", async () => {
    open(false);

    await screen.findByRole("region", { name: "Coste fijo por mes" });
    expect(screen.queryByRole("button", { name: /Guardar/ })).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });

  it("offers operations the three forms, and the extra cost with its help text", async () => {
    open(true);

    await screen.findByRole("region", { name: "Coste fijo por mes" });
    expect(screen.getByRole("button", { name: "Guardar coste fijo" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardar coste extra" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Guardar excepción" })).toBeInTheDocument();
    expect(screen.getByLabelText("Tarifa (€ por mil impresiones)")).toHaveAccessibleDescription(HELP);
  });

  it("offers the months of the campaign's flights for the fixed cost", async () => {
    open(true);
    await screen.findByRole("region", { name: "Coste fijo por mes" });

    const options = within(screen.getByLabelText("Mes del coste fijo")).getAllByRole("option").map((option) => plain(option));
    expect(options).toEqual(["Elige un mes", "septiembre de 2026", "octubre de 2026", "noviembre de 2026"]);
  });

  it("requires a concept: the fixed cost is not sent while it is blank", async () => {
    const { requests } = open(true);
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Coste fijo por mes" });

    await user.selectOptions(screen.getByLabelText("Mes del coste fijo"), "octubre de 2026");
    await user.type(screen.getByLabelText("Importe (€)"), "1000,50");
    await user.type(screen.getByLabelText("Concepto del coste fijo"), "   ");

    expect(screen.getByRole("button", { name: "Guardar coste fijo" })).toBeDisabled();
    expect(requests.filter((request) => request.method === "POST")).toEqual([]);
  });

  it("sends the fixed cost as text, with a point for the comma, and reads the costs again", async () => {
    let costsReads = 0;
    const { requests, onChanged } = open(true, {
      [COSTS_PATH]: () => { costsReads += 1; return reply(200, WITH_COSTS); },
      "POST /margin/campaigns/1/fixed-costs": () => reply(201, fixedCostItem()),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Coste fijo por mes" });

    await user.selectOptions(screen.getByLabelText("Mes del coste fijo"), "octubre de 2026");
    await user.type(screen.getByLabelText("Importe (€)"), "1000,50");
    await user.type(screen.getByLabelText("Concepto del coste fijo"), "Producción");
    await user.click(screen.getByRole("button", { name: "Guardar coste fijo" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({
      year: 2026, month: 10, amount: "1000.50", concept: "Producción",
    });
    await waitFor(() => expect(costsReads).toBe(2));
  });

  it("shows the refusal of a closed month in Spanish, and nothing changes", async () => {
    const { onChanged } = open(true, {
      [COSTS_PATH]: () => reply(200, WITH_COSTS),
      "POST /margin/campaigns/1/fixed-costs": () => reply(409, { code: "month_closed", message: "The month is closed" }),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Coste fijo por mes" });

    await user.selectOptions(screen.getByLabelText("Mes del coste fijo"), "septiembre de 2026");
    await user.type(screen.getByLabelText("Importe (€)"), "500");
    await user.type(screen.getByLabelText("Concepto del coste fijo"), "Producción");
    await user.click(screen.getByRole("button", { name: "Guardar coste fijo" }));

    expect(await screen.findByRole("alert")).toHaveTextContent("El mes ya está cerrado: su coste fijo no se puede cambiar.");
    expect(onChanged).not.toHaveBeenCalled();
  });

  it("sends the extra rate as text", async () => {
    const { requests, onChanged } = open(true, {
      [COSTS_PATH]: () => reply(200, WITH_COSTS),
      "POST /margin/campaigns/1/extra-costs": () => reply(201, extraCostItem()),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Coste extra" });

    await user.type(screen.getByLabelText("Tarifa (€ por mil impresiones)"), "0,5");
    await user.type(screen.getByLabelText("Concepto del coste extra"), "Audiencia");
    await user.click(screen.getByRole("button", { name: "Guardar coste extra" }));

    await waitFor(() => expect(onChanged).toHaveBeenCalled());
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ rate_per_thousand: "0.5", concept: "Audiencia" });
  });

  it("sends a fixed rate typed as a percentage as the rate the API reads, with whether it counts", async () => {
    const { requests } = open(true, {
      [COSTS_PATH]: () => reply(200, WITH_COSTS),
      "POST /margin/campaigns/1/rebate-exceptions": () => reply(201, rebateExceptionItem()),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Excepción de extraprima" });

    await user.selectOptions(screen.getByLabelText("Modo"), "fixed_rate");
    await user.type(screen.getByLabelText("Tasa fija (%)"), "5");
    await user.click(screen.getByLabelText("Suma al contador anual de extraprima"));
    await user.type(screen.getByLabelText("Motivo de la excepción"), "Negociada aparte");
    await user.click(screen.getByRole("button", { name: "Guardar excepción" }));

    await waitFor(() => expect(requests.some((request) => request.method === "POST")).toBe(true));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({
      mode: "fixed_rate", rate: "0.05", counts_towards_counter: false, reason: "Negociada aparte",
    });
  });

  it("asks for no rate and no counter when the campaign returns to the scale", async () => {
    const { requests } = open(true, {
      [COSTS_PATH]: () => reply(200, WITH_COSTS),
      "POST /margin/campaigns/1/rebate-exceptions": () => reply(201, rebateExceptionItem({ mode: "schedule", rate: null, counts_towards_counter: null })),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Excepción de extraprima" });

    await user.selectOptions(screen.getByLabelText("Modo"), "schedule");
    expect(screen.queryByLabelText("Tasa fija (%)")).not.toBeInTheDocument();
    expect(screen.queryByLabelText("Suma al contador anual de extraprima")).not.toBeInTheDocument();
    await user.type(screen.getByLabelText("Motivo de la excepción"), "Vuelve a la escala");
    await user.click(screen.getByRole("button", { name: "Guardar excepción" }));

    await waitFor(() => expect(requests.some((request) => request.method === "POST")).toBe(true));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ mode: "schedule", reason: "Vuelve a la escala" });
  });

  it("names a refused exception in Spanish", async () => {
    open(true, {
      [COSTS_PATH]: () => reply(200, WITH_COSTS),
      "POST /margin/campaigns/1/rebate-exceptions": () => reply(422, { code: "validation_error", message: "x" }),
    });
    const user = userEvent.setup();
    await screen.findByRole("region", { name: "Excepción de extraprima" });

    await user.selectOptions(screen.getByLabelText("Modo"), "fixed_rate");
    await user.type(screen.getByLabelText("Tasa fija (%)"), "150");
    await user.type(screen.getByLabelText("Motivo de la excepción"), "Error");
    await user.click(screen.getByRole("button", { name: "Guardar excepción" }));

    expect(await screen.findByRole("alert")).toHaveTextContent(
      "Revisa los datos: importes y tarifas sin signo y con los decimales permitidos, una tasa fija de 0 a 100 % y el concepto o el motivo escritos.",
    );
  });
});
