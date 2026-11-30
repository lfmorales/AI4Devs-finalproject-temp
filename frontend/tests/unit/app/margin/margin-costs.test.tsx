import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import MarginPage from "@/app/(authenticated)/margin/page";
import { installRoutes, renderAuthenticated, reply } from "../../../helpers/api-pages";
import { campaignCosts, fixedCostItem, margin } from "../../../helpers/margin-data";

vi.mock("@/lib/auth/user-manager", () => ({
  getUserManager: () => ({
    getUser: vi.fn().mockResolvedValue({ access_token: "token", expired: false }),
    removeUser: vi.fn(),
  }),
}));

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

describe("the costs of a campaign on the margin page", () => {
  it("lets operations record a fixed cost and reads the margin again", async () => {
    let marginReads = 0;
    const requests = installRoutes({
      "GET /margin": () => { marginReads += 1; return reply(200, margin()); },
      "GET /margin/campaigns/1/costs": () => reply(200, campaignCosts()),
      "POST /margin/campaigns/1/fixed-costs": () => reply(201, fixedCostItem({ month: 8 })),
    });
    const user = userEvent.setup();
    renderAuthenticated(<MarginPage />, { roles: ["operations"] });

    await user.click(await screen.findByRole("button", { name: "Costes de la campaña" }));
    const dialog = await screen.findByRole("dialog", { name: "Costes de la campaña" });
    await within(dialog).findByRole("region", { name: "Coste fijo por mes" });
    await user.selectOptions(within(dialog).getByLabelText("Mes del coste fijo"), "agosto de 2026");
    await user.type(within(dialog).getByLabelText("Importe (€)"), "500");
    await user.type(within(dialog).getByLabelText("Concepto del coste fijo"), "Producción");
    await user.click(within(dialog).getByRole("button", { name: "Guardar coste fijo" }));

    await waitFor(() => expect(marginReads).toBe(2));
    expect(requests.filter((request) => request.method === "POST").map((request) => request.path)).toEqual([
      "/margin/campaigns/1/fixed-costs",
    ]);
  });

  it("keeps the dialog and the campaign open while the margin is read again, with the cost in force", async () => {
    let saved = false;
    let marginReads = 0;
    // The second reading of the margin is held until the test lets it go: the screen is checked while it is on its way.
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => { release = resolve; });
    installRoutes({
      "GET /margin": async () => { marginReads += 1; if (marginReads > 1) await held; return reply(200, margin()); },
      "GET /margin/campaigns/1/costs": () => reply(200, saved
        ? campaignCosts({ fixed_costs: [{ year: 2026, month: 8, in_force: fixedCostItem({ month: 8, amount: "500.00", concept: "Producción" }), history: [fixedCostItem({ month: 8, amount: "500.00", concept: "Producción" })] }] })
        : campaignCosts()),
      "POST /margin/campaigns/1/fixed-costs": () => { saved = true; return reply(201, fixedCostItem({ month: 8, amount: "500.00", concept: "Producción" })); },
    });
    const user = userEvent.setup();
    renderAuthenticated(<MarginPage />, { roles: ["operations"] });

    await user.click(await screen.findByRole("button", { name: "Costes de la campaña" }));
    const dialog = await screen.findByRole("dialog", { name: "Costes de la campaña" });
    const card = dialog.closest("details");
    await within(dialog).findByRole("region", { name: "Coste fijo por mes" });
    await user.selectOptions(within(dialog).getByLabelText("Mes del coste fijo"), "agosto de 2026");
    await user.type(within(dialog).getByLabelText("Importe (€)"), "500");
    await user.type(within(dialog).getByLabelText("Concepto del coste fijo"), "Producción");
    await user.click(within(dialog).getByRole("button", { name: "Guardar coste fijo" }));

    await waitFor(() => expect(marginReads).toBe(2));
    const still = await screen.findByRole("dialog", { name: "Costes de la campaña" });
    expect(await within(still).findByText(/Producción · Ana Operaciones .* · En vigor$/)).toBeInTheDocument();
    expect(still.closest("details")).toBe(card);
    expect(screen.queryByText("Cargando margen…")).not.toBeInTheDocument();

    release();
    await waitFor(() => expect(screen.getByRole("dialog", { name: "Costes de la campaña" }).closest("details")).toBe(card));
  });

  it("shows finance the costs without any form", async () => {
    installRoutes({
      "GET /margin": () => reply(200, margin()),
      "GET /margin/campaigns/1/costs": () => reply(200, campaignCosts()),
    });
    const user = userEvent.setup();
    renderAuthenticated(<MarginPage />, { roles: ["finance"] });

    await user.click(await screen.findByRole("button", { name: "Costes de la campaña" }));
    const dialog = await screen.findByRole("dialog", { name: "Costes de la campaña" });
    await within(dialog).findByText("Sin coste fijo");
    expect(within(dialog).queryByRole("button", { name: /Guardar/ })).not.toBeInTheDocument();
  });

  it.each([["trading"], ["business"]] as const)("gives %s neither the margin nor its costs", async (role) => {
    const requests = installRoutes({ "GET /margin": () => reply(403, { code: "missing_role", message: "x" }) });
    renderAuthenticated(<MarginPage />, { roles: [role] });

    expect(await screen.findByText("Acceso denegado")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Costes de la campaña" })).not.toBeInTheDocument();
    expect(requests.map((request) => request.path).filter((path) => path.includes("/costs"))).toEqual([]);
  });
});
