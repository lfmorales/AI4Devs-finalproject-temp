import { formatDecimal, formatPercent } from "@/lib/format/decimal";
import { formatInteger } from "@/lib/format/integer";
import { sourceLabelInline } from "@/lib/format/setting-source";
import type { QualityCheck, QualityMetric } from "@/lib/api/status";

/** What the backend names when a carry-over is above the shortfall: "... fell short by 100000". */
const SHORTFALL = /fell short by (\d+(?:\.\d+)?)/;

const MESSAGE_BY_CODE: Record<string, string> = {
  invalid_carryover: "El arrastre necesita un volumen entero de cero o más y un motivo.",
  no_previous_flight: "Es el primer flight de la línea: no tiene un flight anterior del que arrastrar.",
  previous_flight_not_ended: "El flight anterior de la línea aún no ha terminado: el arrastre se podrá registrar cuando acabe.",
  month_closed: "El mes de este flight ya está cerrado: su arrastre no se puede cambiar.",
  flight_not_found: "Este flight ya no existe. Recarga la página.",
  validation_error: "La petición no es válida: revisa el volumen y el motivo.",
};

export const GENERIC_CARRYOVER_ERROR = "No se pudo guardar el arrastre. Inténtalo de nuevo más tarde.";

/** The Spanish message of a refused carry-over, with what to do; `message` is only read for the shortfall. */
export function carryoverErrorMessage(code: string | undefined, message: string | undefined): string {
  if (code === "carryover_exceeds_shortfall") {
    const match = message === undefined ? null : SHORTFALL.exec(message);
    const most = match === null ? "" : `: como máximo ${formatDecimal(match[1] ?? "")}`;
    return `El arrastre supera lo que le faltó al flight anterior${most}. Indica un volumen menor.`;
  }
  if (code !== undefined && code in MESSAGE_BY_CODE) return MESSAGE_BY_CODE[code] ?? GENERIC_CARRYOVER_ERROR;
  return GENERIC_CARRYOVER_ERROR;
}

/** The minimum the server asks of a ratio's denominator, shown as «de 5.000». */
const MINIMUM_VOLUME = 5000;

export const MEASUREMENT_LABEL = "Medición";

const METRIC_LABEL: Record<QualityMetric, string> = { ctr: "CTR", viewability: "Visibilidad", vtr: "VTR" };

/**
 * The label of one quality check, from what the server sent: the status decides the sign and the text, and the
 * percentages are shown as received, so nothing is compared or recomputed here.
 */
export function qualityLabel(check: QualityCheck): string {
  const metric = METRIC_LABEL[check.metric];
  if (check.status === "insufficient_volume") {
    return `${metric}: volumen insuficiente (${formatInteger(check.denominator)} de ${formatInteger(MINIMUM_VOLUME)})`;
  }
  if (check.status === "no_measurement_data") return `${metric}: sin datos de medición`;
  const sign = check.status === "below_threshold" ? "<" : "≥";
  return `${metric} ${formatPercent(check.value_pct)} ${sign} ${formatPercent(check.threshold_pct)} · ${sourceLabelInline(check.threshold_source)}`;
}
