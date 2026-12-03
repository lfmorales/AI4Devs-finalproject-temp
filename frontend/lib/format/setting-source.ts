/** The level that gave a value of the alert settings, as the API names it. */
export type SettingSource = "line" | "campaign" | "default";

const LABEL: Record<SettingSource, string> = { line: "Línea", campaign: "Campaña", default: "Por defecto" };

/** «Línea», «Campaña» or «Por defecto». */
export function sourceLabel(source: SettingSource): string {
  return LABEL[source];
}

/** The same in lower case, for the labels that run on a line («… · campaña»). */
export function sourceLabelInline(source: SettingSource): string {
  return LABEL[source].toLowerCase();
}
