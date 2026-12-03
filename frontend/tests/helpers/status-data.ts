/** Builders of the quality part of a row of GET /campaign-status, shaped as the backend's OpenAPI schema. */
import type { CampaignStatusRow, QualityCheck } from "@/lib/api/status";

/** What a row without a quality check carries: not a measurement campaign, no check, no flag. */
export const NO_QUALITY: Pick<CampaignStatusRow, "measurement_campaign" | "quality_checks" | "quality_flag"> = {
  measurement_campaign: false,
  quality_checks: [],
  quality_flag: false,
};

/** A CTR below its default threshold; override what the test is about. */
export function qualityCheck(overrides: Partial<QualityCheck> = {}): QualityCheck {
  return {
    metric: "ctr",
    status: "below_threshold",
    value_pct: "0.35",
    threshold_pct: "0.40",
    threshold_source: "default",
    denominator: 120000,
    ...overrides,
  };
}
