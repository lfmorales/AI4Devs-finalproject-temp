import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";

import TargetsPage from "@/app/(authenticated)/targets/page";
import { installRoutes, plain, renderAuthenticated, reply } from "../../../helpers/api-pages";
import { campaignValues, defaults, history, migrationRow, row } from "../../../helpers/targets-data";

vi.mock("@/lib/auth/user-manager", () => ({
  getUserManager: () => ({
    getUser: vi.fn().mockResolvedValue({ access_token: "token", expired: false }),
    removeUser: vi.fn(),
  }),
}));

beforeEach(() => vi.clearAllMocks());
afterEach(() => vi.unstubAllGlobals());

const CAMPAIGNS = [
  { id: 1, name: "Campaña en curso", display_name: "Campaña en curso", agency_id: 1, advertiser_id: 1, status: "active",
    start_date: "2026-08-01", end_date: "2026-08-31" },
  { id: 2, name: "Campaña de enero", display_name: "Campaña de enero", agency_id: 1, advertiser_id: 1, status: "active",
    start_date: "2027-01-01", end_date: "2027-01-31" },
];

function region(name: string): HTMLElement {
  return screen.getByRole("region", { name });
}

describe("the defaults screen", () => {
  it("shows the eight defaults, each with its value in force and its history", async () => {
    installRoutes({ "GET /targets/defaults": () => reply(200, defaults()), "GET /campaigns": () => reply(200, CAMPAIGNS) });

    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    expect(await screen.findByRole("heading", { level: 1, name: "Objetivos y umbrales" })).toBeInTheDocument();
    const expected: [string, string][] = [
      ["Margen objetivo por defecto · Display (Directo y Deal)", "40,00"],
      ["Margen objetivo por defecto · DOOH", "25,00"],
      ["Margen objetivo por defecto · CTV", "25,00"],
      ["Umbral por defecto · Display · CTR", "0,40"],
      ["Umbral por defecto · Display · Visibilidad", "65,00"],
      ["Umbral por defecto · Vídeo · CTR", "0,10"],
      ["Umbral por defecto · Vídeo · Visibilidad", "65,00"],
      ["Umbral por defecto · Vídeo · VTR", "75,00"],
    ];
    for (const [title, value] of expected) {
      const block = region(title);
      expect(plain(within(block).getByText(/^En vigor:/))).toBe(`En vigor: ${value} %`);
      expect(within(block).getAllByRole("listitem")).toHaveLength(1);
    }
  });

  it("says «Valor inicial» for a default the migration inserted, which has no author", async () => {
    installRoutes({ "GET /targets/defaults": () => reply(200, defaults()), "GET /campaigns": () => reply(200, CAMPAIGNS) });

    renderAuthenticated(<TargetsPage />, { roles: ["finance"] });

    const block = await screen.findByRole("region", { name: "Umbral por defecto · Vídeo · VTR" });
    expect(plain(within(block).getByRole("listitem"))).toBe("75,00 % · Valor inicial · 01/09/2026 00:00 · En vigor");
  });

  it("shows the author by name beside each value of a history, the latest first", async () => {
    const changed = defaults();
    changed.thresholds[4] = {
      format_kind: "video", metric: "vtr",
      ...history(row({ id: 20, value: "70.00", created_by_name: "Luis Operaciones", created_at: "2026-11-02T10:15:00" }), migrationRow("75.00", 8)),
    };
    installRoutes({ "GET /targets/defaults": () => reply(200, changed), "GET /campaigns": () => reply(200, CAMPAIGNS) });

    renderAuthenticated(<TargetsPage />, { roles: ["finance"] });

    const block = await screen.findByRole("region", { name: "Umbral por defecto · Vídeo · VTR" });
    expect(within(block).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      "70,00 % · Luis Operaciones · 02/11/2026 10:15 · En vigor",
      "75,00 % · Valor inicial · 01/09/2026 00:00",
    ]);
    expect(plain(within(block).getByText(/^En vigor:/))).toBe("En vigor: 70,00 %");
  });

  it("lets operations change the video VTR default to 70 and shows 70 in force and the previous 75 in the history", async () => {
    let saved = false;
    const after = defaults();
    after.thresholds[4] = {
      format_kind: "video", metric: "vtr",
      ...history(row({ id: 20, value: "70.00", created_by_name: "Ana Operaciones", created_at: "2026-11-02T10:15:00" }), migrationRow("75.00", 8)),
    };
    const requests = installRoutes({
      "GET /targets/defaults": () => reply(200, saved ? after : defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/quality-thresholds": () => { saved = true; return reply(201, {}); },
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Umbral por defecto · Vídeo · VTR" });
    await user.type(within(block).getByLabelText("Valor (%)"), "70");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(plain(within(screen.getByRole("region", { name: "Umbral por defecto · Vídeo · VTR" })).getByText(/^En vigor:/))).toBe("En vigor: 70,00 %"));
    const updated = screen.getByRole("region", { name: "Umbral por defecto · Vídeo · VTR" });
    expect(within(updated).getAllByRole("listitem").map((item) => plain(item))).toEqual([
      "70,00 % · Ana Operaciones · 02/11/2026 10:15 · En vigor",
      "75,00 % · Valor inicial · 01/09/2026 00:00",
    ]);
    expect(requests.filter((request) => request.method === "POST")).toEqual([
      { method: "POST", path: "/targets/defaults/quality-thresholds", body: { format_kind: "video", metric: "vtr", threshold_pct: "70" } },
    ]);
  });

  it("lets operations change the display target margin default, sending the text as typed", async () => {
    const requests = installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/target-margins": () => reply(201, {}),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Margen objetivo por defecto · Display (Directo y Deal)" });
    await user.type(within(block).getByLabelText("Valor (%)"), "45.50");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(1));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ channel_family: "display", target_margin_pct: "45.50" });
  });

  it("sends the text trimmed, so a stray space does not make the server refuse a value", async () => {
    const requests = installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/target-margins": () => reply(201, {}),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Margen objetivo por defecto · CTV" });
    await user.type(within(block).getByLabelText("Valor (%)"), "  30.00 ");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    await waitFor(() => expect(requests.filter((request) => request.method === "POST")).toHaveLength(1));
    expect(requests.find((request) => request.method === "POST")?.body).toEqual({ channel_family: "ctv", target_margin_pct: "30.00" });
  });

  it("shows the access denied screen when saving is refused with a 403, and not a message about the value", async () => {
    installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/target-margins": () => reply(403, { code: "missing_role", message: "x" }),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Margen objetivo por defecto · DOOH" });
    await user.type(within(block).getByLabelText("Valor (%)"), "30");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    expect(await screen.findByText("Acceso denegado")).toBeInTheDocument();
    expect(screen.queryByText(/No se pudo guardar/)).not.toBeInTheDocument();
  });

  it("shows the expired session screen when saving is refused with a 401", async () => {
    installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/target-margins": () => reply(401, { code: "invalid_token", message: "x" }),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Margen objetivo por defecto · DOOH" });
    await user.type(within(block).getByLabelText("Valor (%)"), "30");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    expect(await screen.findByRole("heading", { name: "Sesión caducada" })).toBeInTheDocument();
    expect(screen.queryByText(/No se pudo guardar/)).not.toBeInTheDocument();
  });

  it("shows finance every default and its history and offers no form", async () => {
    installRoutes({ "GET /targets/defaults": () => reply(200, defaults()), "GET /campaigns": () => reply(200, CAMPAIGNS) });

    renderAuthenticated(<TargetsPage />, { roles: ["finance"] });

    await screen.findByRole("region", { name: "Umbral por defecto · Vídeo · VTR" });
    expect(screen.getAllByText(/^En vigor:/)).toHaveLength(8);
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Guardar" })).not.toBeInTheDocument();
  });

  it("shows a refused value in Spanish, beside its form, and keeps what was typed", async () => {
    installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "POST /targets/defaults/target-margins": () => reply(422, { code: "validation_error", message: "Validation failed" }),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const block = await screen.findByRole("region", { name: "Margen objetivo por defecto · DOOH" });
    await user.type(within(block).getByLabelText("Valor (%)"), "101");
    await user.click(within(block).getByRole("button", { name: "Guardar" }));

    expect(await within(block).findByRole("alert")).toHaveTextContent(
      "El valor debe ser un porcentaje de 0 a 100 con dos decimales como máximo.",
    );
    expect(within(block).getByLabelText("Valor (%)")).toHaveValue("101");
    expect(within(block).getByText(/^En vigor:/)).toBeInTheDocument();
  });

  it.each([["business"], ["trading"]] as const)("gives %s neither the screen nor a form", async (role) => {
    installRoutes({
      "GET /targets/defaults": () => reply(403, { code: "missing_role", message: "x" }),
      "GET /campaigns": () => reply(403, { code: "missing_role", message: "x" }),
    });

    renderAuthenticated(<TargetsPage />, { roles: [role] });

    expect(await screen.findByText("Acceso denegado")).toBeInTheDocument();
    expect(screen.queryByText("Objetivos y umbrales")).not.toBeInTheDocument();
    expect(screen.queryByRole("textbox")).not.toBeInTheDocument();
  });
});

describe("the campaign selector of the defaults screen", () => {
  it("lists every campaign, also one whose flights have not started, and opens its dialog with its lines", async () => {
    const requests = installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "GET /targets/campaigns/2": () => reply(200, campaignValues({ campaign_id: 2 })),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    const selector = await screen.findByLabelText("Campaña");
    expect(within(selector).getAllByRole("option").map((option) => option.textContent)).toEqual([
      "Elige una campaña", "Campaña en curso", "Campaña de enero",
    ]);
    await user.selectOptions(selector, "Campaña de enero");
    await user.click(screen.getByRole("button", { name: "Abrir objetivos y avisos" }));

    const dialog = await screen.findByRole("dialog", { name: "Objetivos y avisos de la campaña" });
    expect(await within(dialog).findByRole("region", { name: "Línea 1 · Directo" })).toBeInTheDocument();
    expect(within(dialog).getByRole("region", { name: "Línea 2 · CTV" })).toBeInTheDocument();
    expect(requests.map((request) => request.path)).toContain("/targets/campaigns/2");
  });

  it("offers the selector to finance too, who then reads the dialog without a form", async () => {
    installRoutes({
      "GET /targets/defaults": () => reply(200, defaults()),
      "GET /campaigns": () => reply(200, CAMPAIGNS),
      "GET /targets/campaigns/2": () => reply(200, campaignValues({ campaign_id: 2 })),
    });
    const user = userEvent.setup();
    renderAuthenticated(<TargetsPage />, { roles: ["finance"] });

    await user.selectOptions(await screen.findByLabelText("Campaña"), "Campaña de enero");
    await user.click(screen.getByRole("button", { name: "Abrir objetivos y avisos" }));

    const dialog = await screen.findByRole("dialog", { name: "Objetivos y avisos de la campaña" });
    await within(dialog).findByRole("region", { name: "Línea 1 · Directo" });
    expect(within(dialog).queryByRole("textbox")).not.toBeInTheDocument();
    expect(within(dialog).queryByRole("button", { name: /Guardar|Volver al valor heredado|Marcar|Quitar/ })).not.toBeInTheDocument();
  });

  it("keeps the open button disabled until a campaign is chosen", async () => {
    installRoutes({ "GET /targets/defaults": () => reply(200, defaults()), "GET /campaigns": () => reply(200, CAMPAIGNS) });

    renderAuthenticated(<TargetsPage />, { roles: ["operations"] });

    expect(await screen.findByRole("button", { name: "Abrir objetivos y avisos" })).toBeDisabled();
  });
});
