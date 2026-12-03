import type { RoleName } from "../support/e2e-users";
import { apiAs, type E2eUserName, expect, signInAs, test } from "../support/fixtures";
import { flightsOf, readMargin } from "../support/margin";
import { readStatus, targetsRoutes, TARGET_TEXT } from "../support/targets";

// Each profile is its own E2E user, seeded with exactly its roles by the global setup: no case changes any user's
// roles, so the cases are independent of each other and of their order.
const PAGES = [
  { link: "Campañas", path: "/campaigns", api: /\/api\/campaigns(\?|$)/ },
  { link: "Estado", path: "/status", api: /\/api\/campaign-status(\?|$)/ },
  { link: "Margen", path: "/margin", api: /\/api\/margin(\?|$)/ },
  { link: "Objetivos y umbrales", path: "/targets", api: /\/api\/targets\/defaults(\?|$)/ },
  // The billing reads nothing until a month is chosen: the screen itself is what answers.
  { link: "Facturación", path: "/billing", api: null },
  { link: "Excepciones", path: "/exceptions", api: /\/api\/ingestion-exceptions(\?|$)/ },
  { link: "Catálogo Adform", path: "/dsp-catalog", api: /\/api\/dsp-catalog(\?|$)/ },
] as const;
type Page = (typeof PAGES)[number];

/** The access matrix, page by page: the pages each role may open. */
const OPENS: Record<RoleName, readonly string[]> = {
  operations: PAGES.map((page) => page.path),
  finance: ["/campaigns", "/status", "/margin", "/targets", "/billing"],
  business: ["/campaigns", "/status"],
  trading: ["/status"],
};

const PROFILES: { name: string; user: E2eUserName; roles: RoleName[] }[] = [
  { name: "operations", user: "operations", roles: ["operations"] },
  { name: "finance", user: "finance", roles: ["finance"] },
  { name: "business", user: "business", roles: ["business"] },
  { name: "trading", user: "trading", roles: ["trading"] },
  { name: "finance and trading, the union of both", user: "finance-trading", roles: ["finance", "trading"] },
  { name: "business and trading, the union of both", user: "business-trading", roles: ["business", "trading"] },
];

const allowedFor = (roles: RoleName[]): Page[] => PAGES.filter((page) => roles.some((role) => OPENS[role].includes(page.path)));

test.describe("the pages each profile may open, each with its own E2E user and the roles held in the database", () => {
  for (const profile of PROFILES) {
    test(`${profile.name}: the links shown on sign-in, 'Acceso denegado' on the rest by direct URL`, async ({ page }) => {
      const allowed = allowedFor(profile.roles);
      const refused = PAGES.filter((candidate) => !allowed.includes(candidate));
      await signInAs(page, profile.user);

      const navigation = page.getByRole("navigation", { name: "Principal" });

      // The daily status is open to every role: it is where every profile starts.
      const start = page.waitForResponse(PAGES[1].api);
      await page.goto("/status");
      expect((await start).status()).toBe(200);
      await expect(navigation).toBeVisible();

      // The navigation shows, as soon as the session starts, exactly the links the roles of the profile open.
      await expect(navigation.getByRole("link")).toHaveCount(allowed.length);
      for (const target of PAGES) {
        await expect(navigation.getByRole("link", { name: target.link })).toHaveCount(allowed.includes(target) ? 1 : 0);
      }

      // Each page the profile may open is reached through its link and the backend serves it.
      for (const target of allowed.filter((candidate) => candidate.path !== "/status")) {
        if (target.api === null) {
          await navigation.getByRole("link", { name: target.link }).click();
          await expect(page.getByRole("heading", { level: 1, name: target.link })).toBeVisible();
          continue;
        }
        const response = page.waitForResponse(target.api);
        await navigation.getByRole("link", { name: target.link }).click();
        expect((await response).status(), `${target.path} for ${profile.name}`).toBe(200);
      }

      // A page the profile may not open has no link, so it is reached by direct URL only: the backend still refuses it.
      for (const target of refused) {
        await page.goto(target.path);
        await expect(page.getByRole("heading", { name: "Acceso denegado" })).toBeVisible();
      }
    });
  }
});

// desk-costs: the costs of a campaign are figures of the margin, so business and trading reach none of them.
const COST_TEXT = /Coste fijo|Coste extra|Costes de la campaña|Tasa fija|Sin extraprima|suma al contador/;

test.describe("the costs of a campaign, out of reach of business and trading", () => {
  for (const user of ["business", "trading"] as const) {
    test(`${user}: 403 on the margin and on the four routes of the costs, and no cost on any page`, async ({ page, api }) => {
      const margin = await readMargin(api);
      const flight = flightsOf(margin)[0];
      const campaign = margin.campaigns[0];
      expect(campaign && flight, "a campaign of the demonstration data").toBeTruthy();
      const id = (campaign as { campaign_id: number }).campaign_id;
      const month = { year: (flight as { period_year: number }).period_year, month: (flight as { period_month: number }).period_month };

      const as = await apiAs(user);
      try {
        const refused = [
          await as.get("margin"),
          await as.get(`margin/campaigns/${id}/costs`),
          await as.post(`margin/campaigns/${id}/fixed-costs`, { data: { ...month, amount: "100.00", concept: "E2E" } }),
          await as.post(`margin/campaigns/${id}/extra-costs`, { data: { rate_per_thousand: "0.50", concept: "E2E" } }),
          await as.post(`margin/campaigns/${id}/rebate-exceptions`, { data: { mode: "none", counts_towards_counter: true, reason: "E2E" } }),
        ];
        for (const response of refused) {
          expect(response.status(), response.url()).toBe(403);
          expect(((await response.json()) as { code: string }).code).toBe("missing_role");
        }
      } finally {
        await as.dispose();
      }

      await signInAs(page, user);
      const opened = user === "business" ? ["/status", "/campaigns", "/margin"] : ["/status", "/margin"];
      for (const path of opened) {
        await page.goto(path);
        await expect(page.getByRole("heading").first()).toBeVisible();
        await expect(page.getByRole("status").filter({ hasText: /^Cargando/ })).toHaveCount(0);
        await expect(page.getByText(COST_TEXT), `${path} for ${user}`).toHaveCount(0);
      }
    });
  }
});

// desk-alerts: the targets and thresholds are settings of the control desk and the margin figures they bring are costs
// and margins, so business and trading reach none of them.
test.describe("the targets and the target margins, out of reach of business and trading", () => {
  for (const user of ["business", "trading"] as const) {
    test(`${user}: 403 on the seven routes of the targets, no link and no target figure on any page`, async ({ page, api }) => {
      const campaign = (await readMargin(api)).campaigns[0];
      expect(campaign, "a campaign of the demonstration data").toBeTruthy();

      const as = await apiAs(user);
      try {
        for (const route of targetsRoutes((campaign as { campaign_id: number }).campaign_id)) {
          const response = route.method === "GET" ? await as.get(route.path) : await as.post(route.path, { data: route.body });
          expect(response.status(), `${route.method} ${route.path}`).toBe(403);
          expect(((await response.json()) as { code: string }).code).toBe("missing_role");
        }
      } finally {
        await as.dispose();
      }

      await signInAs(page, user);
      const navigation = page.getByRole("navigation", { name: "Principal" });
      for (const path of user === "business" ? ["/status", "/campaigns"] : ["/status"]) {
        await page.goto(path);
        await expect(page.getByRole("heading").first()).toBeVisible();
        await expect(page.getByRole("status").filter({ hasText: /^Cargando/ })).toHaveCount(0);
        await expect(navigation.getByRole("link", { name: "Objetivos y umbrales" })).toHaveCount(0);
        await expect(page.getByText(TARGET_TEXT), `${path} for ${user}`).toHaveCount(0);
      }
    });
  }

  test("trading reads the quality checks of the daily status, and business too, without any target margin", async ({ page }) => {
    for (const user of ["trading", "business"] as const) {
      const as = await apiAs(user);
      try {
        const rows = await readStatus(as);
        expect(rows.some((row) => row.quality_checks.length > 0), `${user}: a flight with a quality check`).toBe(true);
      } finally {
        await as.dispose();
      }
    }
    await signInAs(page, "trading");
    await page.goto("/status");
    await expect(page.getByText(/CTR\s[\d.,]+\s%\s<\s[\d.,]+\s%/).first()).toBeVisible();
  });
});
