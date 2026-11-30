import type { ExtraCostRequest, FixedCostRequest, RebateExceptionMode, RebateExceptionRequest } from "@/lib/api/margin";

/** A month of the campaign's flights, which a fixed cost is recorded for. */
export interface CampaignMonth {
  year: number;
  month: number;
}

/** The value of a month in its select: «2026-10». Only compared, never parsed. */
export function monthKey({ year, month }: CampaignMonth): string {
  return `${year}-${month < 10 ? "0" : ""}${month}`;
}

export interface FixedCostFields {
  monthKey: string;
  amount: string;
  concept: string;
}

export interface ExtraCostFields {
  rate: string;
  concept: string;
}

export interface ExceptionFields {
  mode: RebateExceptionMode;
  percent: string;
  counts: boolean;
  reason: string;
}

export const NEW_FIXED_COST: FixedCostFields = { monthKey: "", amount: "", concept: "" };
export const NEW_EXTRA_COST: ExtraCostFields = { rate: "", concept: "" };
// A new exception adds to the group's counter unless the user unticks it: it is what the scale itself would do.
export const NEW_EXCEPTION: ExceptionFields = { mode: "none", percent: "", counts: true, reason: "" };

/** Zero or more, with a comma or a point: two decimals for an amount, six for a rate, four for a percentage. */
const AMOUNT = /^\d+(?:[.,]\d{1,2})?$/;
const RATE = /^\d+(?:[.,]\d{1,6})?$/;
const PERCENT = /^(\d{1,3})(?:[.,](\d{1,4}))?$/;

/** The request of the fixed cost, or null while it is incomplete. The amount stays text: its comma becomes a point. */
export function toFixedCostRequest(fields: FixedCostFields, months: readonly CampaignMonth[]): FixedCostRequest | null {
  const chosen = months.find((month) => monthKey(month) === fields.monthKey);
  const amount = fields.amount.trim();
  const concept = fields.concept.trim();
  if (chosen === undefined || !AMOUNT.test(amount) || concept === "") return null;
  return { year: chosen.year, month: chosen.month, amount: amount.replace(",", "."), concept };
}

export function toExtraCostRequest(fields: ExtraCostFields): ExtraCostRequest | null {
  const rate = fields.rate.trim();
  const concept = fields.concept.trim();
  if (!RATE.test(rate) || concept === "") return null;
  return { rate_per_thousand: rate.replace(",", "."), concept };
}

/**
 * The rate the API reads from a percentage typed by the user, by moving its decimal point two places: the text is
 * rearranged, never converted ("5" is "0.05", "12,5" is "0.125", "100" is "1"). Null when it is not a percentage.
 */
export function percentToRate(percent: string): string | null {
  const match = PERCENT.exec(percent.trim());
  if (match === null) return null;
  const [, integer = "", fraction = ""] = match;
  const padded = integer.padStart(3, "0");
  const whole = padded.slice(0, padded.length - 2).replace(/^0+(?=\d)/, "");
  const decimals = `${padded.slice(padded.length - 2)}${fraction}`.replace(/0+$/, "");
  return decimals === "" ? whole : `${whole}.${decimals}`;
}

/** The request of the exception, or null while it is incomplete: a rate only with a fixed rate, the counter with every
 * mode but «Según escala», and a reason always. */
export function toExceptionRequest(fields: ExceptionFields): RebateExceptionRequest | null {
  const reason = fields.reason.trim();
  if (reason === "") return null;
  if (fields.mode === "schedule") return { mode: "schedule", reason };
  if (fields.mode === "none") return { mode: "none", counts_towards_counter: fields.counts, reason };
  const rate = percentToRate(fields.percent);
  if (rate === null) return null;
  return { mode: "fixed_rate", rate, counts_towards_counter: fields.counts, reason };
}
