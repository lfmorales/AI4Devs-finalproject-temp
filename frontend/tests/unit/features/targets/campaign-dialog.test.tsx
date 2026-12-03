import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import MarginPage from "@/app/(authenticated)/margin/page";
import { installRoutes, plain, renderAuthenticated, reply } from "../../../helpers/api-pages";
import { margin } from "../../../helpers/margin-data";
import { campaignValues, history, lineValues, migrationRow, row } from "../../../helpers/targets-data";
import type { CampaignValues } from "@/lib/api/targets";

vi.mock("@/lib/auth/user-manager", () => ({
  getUserManager: () => ({
    getUser: vi.fn().mockResolvedValue({ access_token: "token", expired: false }),
    removeUser: vi.fn(),
  }),
}));

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

const DIALOG = "Objetivos y avisos de la campaña";

/** The margin page with the dialog of its only campaign open. */
async function openDialog(user: ReturnType<typeof userEvent.setup>, roles: ("operations" | "finance")[]) {
  renderAuthenticated(<MarginPage />, { roles });
  await user.click(await screen.findByRole("button", { name: DIALOG }));
  const dialog = await screen.findByRole("dialog", { name: DIALOG });
  await within(dialog).findByRole("region", { name: "Línea 1 · Directo" });
  return dialog;
}

function marginRoutes(values: () => CampaignValues, extra: Parameters<typeof installRoutes>[0] = {}) {
  return installRoutes({
    "GET /margin": () => reply(200, margin()),
    "GET /targets/campaigns/1": () => reply(200, values()),
    ...extra,
  });
}

describe("the campaign dialog: what it shows", () => {
  it("shows the target margin and the thresholds of each line with the level that gave them", async () => {
    marginRoutes(() => campaignValues({
      lines: [
        lineValues({
          target_margin: { ...history(row({ id: 3, value: "30.00" })), resolved: { value: "30.00", source: "line" } },
          thresholds: [
            { metric: "ctr", ...history(), resolved: { value: "0.55", source: "campaign" } },
            { metric: "viewability", ...history(), resolved: { value: "65.00", source: "default" } },
          ],
        }),
      ],
    }));
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    const line = within(dialog).getByRole("region", { name: "Línea 1 · Directo" });
    expect(plain(within(within(line).getByRole("region", { name: "Margen objetivo de la línea 1" })).getByText(/^Valor aplicado:/)))
      .toBe("Valor aplicado: 30,00 % · Línea");
    expect(plain(within(within(line).getByRole("region", { name: "Umbral de la línea 1 · CTR" })).getByText(/^Valor aplicado:/)))
      .toBe("Valor aplicado: 0,55 % · Campaña");
    expect(plain(within(within(line).getByRole("region", { name: "Umbral de la línea 1 · Visibilidad" })).getByText(/^Valor aplicado:/)))
      .toBe("Valor aplicado: 65,00 % · Por defecto");
  });

  it("lists only the metrics that apply to each line", async () => {
    marginRoutes(() => campaignValues());
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    const ctv = within(dialog).getByRole("region", { name: "Línea 2 · CTV" });
    expect(within(ctv).getAllByRole("region").map((block) => block.getAttribute("aria-label"))).toEqual([
      "Margen objetivo de la línea 2", "Umbral de la línea 2 · VTR",
    ]);
  });

  it("shows the target margin and the thresholds of the campaign, each with its history by name", async () => {
    marginRoutes(() => campaignValues({
      target_margin: history(
        row({ id: 9, value: "35.00", created_by_name: "Luis Operaciones", created_at: "2026-11-03T08:00:00" }),
        row({ id: 8, value: null, created_by_name: "Ana Operaciones", created_at: "2026-11-01T08:00:00" }),
      ),
    }));
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la campaña" });
    expect(plain(within(block).getByText(/^En vigor:/))).toBe("En vigor: 35,00 %");
    expect(within(block).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      "35,00 % · Luis Operaciones · 03/11/2026 08:00 · En vigor",
      "Volver al valor heredado · Ana Operaciones · 01/11/2026 08:00",
    ]);
    const kinds = within(dialog).getAllByRole("region").map((r) => r.getAttribute("aria-label")).filter((name) => name?.startsWith("Umbral de la campaña"));
    expect(kinds).toEqual([
      "Umbral de la campaña · Display · CTR", "Umbral de la campaña · Display · Visibilidad",
      "Umbral de la campaña · Vídeo · CTR", "Umbral de la campaña · Vídeo · Visibilidad", "Umbral de la campaña · Vídeo · VTR",
    ]);
  });

  it("says «Sin valor propio» for a value nobody recorded and shows the default it falls back to", async () => {
    marginRoutes(() => campaignValues());
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la línea 1" });
    expect(within(block).getByText("Sin valor propio")).toBeInTheDocument();
    expect(plain(within(block).getByText(/^Valor aplicado:/))).toBe("Valor aplicado: 40,00 % · Por defecto");
  });

  it("shows the measurement flag with its history by name", async () => {
    marginRoutes(() => campaignValues({
      measurement: {
        in_force: true,
        history: [
          { id: 2, measurement: true, created_by: 7, created_by_name: "Ana Operaciones", created_at: "2026-11-02T10:00:00" },
          { id: 1, measurement: false, created_by: 8, created_by_name: "Luis Operaciones", created_at: "2026-11-01T10:00:00" },
        ],
      },
    }));
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    const block = within(dialog).getByRole("region", { name: "Medición" });
    expect(within(block).getByText("Es una campaña de medición")).toBeInTheDocument();
    expect(within(block).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      "Marcada · Ana Operaciones · 02/11/2026 10:00 · En vigor", "Sin marca · Luis Operaciones · 01/11/2026 10:00",
    ]);
  });

  it("shows finance every value, source and history and offers no form", async () => {
    marginRoutes(() => campaignValues());
    const user = userEvent.setup();

    const dialog = await openDialog(user, ["finance"]);

    expect(within(dialog).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /Guardar|Volver al valor heredado|Marcar|Quitar/ })).not.toBeInTheDocument();
    expect(within(dialog).getByRole("button", { name: "Cerrar" })).toBeInTheDocument();
  });
});

describe("the campaign dialog: what operations records", () => {
  it("records a line's target margin and shows it with the source «Línea»", async () => {
    let saved = false;
    const requests = marginRoutes(
      () => saved
        ? campaignValues({ lines: [
          lineValues({ target_margin: { ...history(row({ id: 5, value: "30.00", created_by_name: "Ana Operaciones", created_at: "2026-11-02T10:15:00" })), resolved: { value: "30.00", source: "line" } } }),
        ] })
        : campaignValues(),
      { "POST /targets/campaigns/1/target-margins": () => { saved = true; return reply(201, {}); } },
    );
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la línea 1" });
    await user.type(within(block).getByLabelText("Valor (%)"), "30");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(plain(within(within(screen.getByRole("dialog", { name: DIALOG })).getByRole("region", { name: "Margen objetivo de la línea 1" })).getByText(/^Valor aplicado:/))).toBe("Valor aplicado: 30,00 % · Línea"));
    expect(requests.filter((request) => request.method === "POST")).toEqual([
      { method: "POST", path: "/targets/campaigns/1/target-margins", body: { campaign_line_id: 10, target_margin_pct: "30" } },
    ]);
  });

  it("records the target margin of the campaign itself with no line", async () => {
    const requests = marginRoutes(() => campaignValues(), { "POST /targets/campaigns/1/target-margins": () => reply(201, {}) });
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la campaña" });
    await user.type(within(block).getByLabelText("Valor (%)"), "35");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(1));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ campaign_line_id: null, target_margin_pct: "35" });
  });

  it("records a campaign threshold with its format kind and a line threshold without one", async () => {
    const requests = marginRoutes(() => campaignValues(), { "POST /targets/campaigns/1/quality-thresholds": () => reply(201, {}) });
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    const campaignBlock = within(dialog).getByRole("region", { name: "Umbral de la campaña · Vídeo · VTR" });
    await user.type(within(campaignBlock).getByLabelText("Valor (%)"), "60");
    await user.click(within(campaignBlock).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(1));
    const lineBlock = within(dialog).getByRole("region", { name: "Umbral de la línea 1 · CTR" });
    await user.type(within(lineBlock).getByLabelText("Valor (%)"), "0.5");
    await user.click(within(lineBlock).getByRole("button", { name: "Guardar" }));
    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(2));

    expect(requests.filter((request) => request.method === "POST").map((request) => request.body)).toEqual([
      { campaign_line_id: null, format_kind: "video", metric: "vtr", threshold_pct: "60" },
      { campaign_line_id: 10, metric: "ctr", threshold_pct: "0.5" },
    ]);
  });

  it("returns a value to its inherited one with «Volver al valor heredado», which records a row with no value", async () => {
    const requests = marginRoutes(
      () => campaignValues({ lines: [
        lineValues({ target_margin: { ...history(row({ id: 5, value: "30.00" })), resolved: { value: "30.00", source: "line" } } }),
      ] }),
      { "POST /targets/campaigns/1/target-margins": () => reply(201, {}) },
    );
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la línea 1" });
    await user.click(within(block).getByRole("button", { name: "Volver al valor heredado" }));

    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(1));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ campaign_line_id: 10, target_margin_pct: null });
  });

  it("offers «Volver al valor heredado» only where a value of its own is in force", async () => {
    marginRoutes(() => campaignValues());
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    expect(within(dialog).queryByRole("button", { name: "Volver al valor heredado" })).not.toBeInTheDocument();
  });

  it("marks the campaign as a measurement campaign and removes the mark", async () => {
    let marked = false;
    const requests = marginRoutes(
      () => campaignValues({ measurement: { in_force: marked, history: [] } }),
      { "POST /targets/campaigns/1/measurement": (request) => { marked = (request.body as { measurement: boolean }).measurement; return reply(201, {}); } },
    );
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    await user.click(within(within(dialog).getByRole("region", { name: "Medición" })).getByRole("button", { name: "Marcar como campaña de medición" }));
    const removal = await within(dialog).findByRole("button", { name: "Quitar la marca de medición" });
    await user.click(removal);

    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(2));
    expect(requests.filter((request) => request.method === "POST").map((request) => request.body)).toEqual([
      { measurement: true }, { measurement: false },
    ]);
  });

  it.each([
    ["validation_error", 422, "El valor debe ser un porcentaje de 0 a 100 con dos decimales como máximo."],
    ["metric_not_evaluated", 422, "Esa métrica no se evalúa en esta línea: guarda solo las que se muestran."],
    ["campaign_line_not_found", 404, "La línea ya no existe en la campaña. Cierra el diálogo y ábrelo de nuevo."],
    ["campaign_not_found", 404, "La campaña ya no existe."],
    ["internal_error", 500, "No se pudo guardar. Inténtalo de nuevo más tarde."],
  ])("shows the refusal %s in Spanish and keeps the dialog open with what was typed", async (code, status, message) => {
    marginRoutes(() => campaignValues(), { "POST /targets/campaigns/1/target-margins": () => reply(status, { code, message: "x" }) });
    const user = userEvent.setup();
    const dialog = await openDialog(user, ["operations"]);

    const block = within(dialog).getByRole("region", { name: "Margen objetivo de la línea 1" });
    await user.type(within(block).getByLabelText("Valor (%)"), "30");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    expect(await within(dialog).findByRole("alert")).toHaveTextContent(message);
    expect(screen.getByRole("dialog", { name: DIALOG })).toBe(dialog);
    expect(within(block).getByLabelText("Valor (%)")).toHaveValue("30");
  });
});

describe("the campaign dialog on the margin page", () => {
  it("offers «Objetivos y avisos de la campaña» beside «Costes de la campaña» to operations and finance", async () => {
    marginRoutes(() => campaignValues());
    renderAuthenticated(<MarginPage />, { roles: ["operations", "finance"] });

    const costs = await screen.findByRole("button", { name: "Costes de la campaña" });
    const targets = screen.getByRole("button", { name: DIALOG });
    expect(costs.parentElement).toBe(targets.parentElement);
  });

  it.each([["business"], ["trading"]] as const)("gives %s no margin page and so no dialog", async (role) => {
    installRoutes({ "GET /margin": () => reply(403, { code: "missing_role", message: "x" }) });
    renderAuthenticated(<MarginPage />, { roles: [role] });

    expect(await screen.findByText("Acceso denegado")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: DIALOG })).not.toBeInTheDocument();
  });

  it("keeps the dialog and the campaign open while the margin is read again, with the value in force", async () => {
    let saved = false;
    let marginReads = 0;
    // The second reading of the margin is held until the test lets it go: the screen is checked while it is on its way.
    let release: () => void = () => undefined;
    const held = new Promise<void>((resolve) => { release = resolve; });
    installRoutes({
      "GET /margin": async () => { marginReads += 1; if (marginReads > 1) await held; return reply(200, margin()); },
      "GET /targets/campaigns/1": () => reply(200, saved
        ? campaignValues({ target_margin: history(row({ id: 5, value: "35.00", created_by_name: "Ana Operaciones", created_at: "2026-11-02T10:15:00" }), migrationRow("40.00", 1)) })
        : campaignValues()),
      "POST /targets/campaigns/1/target-margins": () => { saved = true; return reply(201, {}); },
    });
    const user = userEvent.setup();
    renderAuthenticated(<MarginPage />, { roles: ["operations"] });

    await user.click(await screen.findByRole("button", { name: DIALOG }));
    const dialog = await screen.findByRole("dialog", { name: DIALOG });
    const card = dialog.closest("details");
    const block = await within(dialog).findByRole("region", { name: "Margen objetivo de la campaña" });
    await user.type(within(block).getByLabelText("Valor (%)"), "35");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(marginReads).toBe(2));
    const still = await screen.findByRole("dialog", { name: DIALOG });
    expect(await within(still).findByText(/35,00 % · Ana Operaciones .* · En vigor$/)).toBeInTheDocument();
    expect(still.closest("details")).toBe(card);
    expect(screen.queryByText("Cargando margen…")).not.toBeInTheDocument();

    release();
    await waitFor(() => expect(screen.getByRole("dialog", { name: DIALOG }).closest("details")).toBe(card));
  });
});
