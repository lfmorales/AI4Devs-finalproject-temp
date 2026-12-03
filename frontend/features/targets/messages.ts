import type { FamilyName, KindName, MetricName } from "@/lib/api/targets";

export const PAGE_TITLE = "Objetivos y umbrales";
export const DIALOG_TITLE = "Objetivos y avisos de la campaña";
export const INHERIT_LABEL = "Volver al valor heredado";
export const NO_OWN_VALUE = "Sin valor propio";
export const INITIAL_VALUE_AUTHOR = "Valor inicial";

export const FAMILY_LABEL: Record<FamilyName, string> = { display: "Display (Directo y Deal)", dooh: "DOOH", ctv: "CTV" };
export const KIND_LABEL: Record<KindName, string> = { display: "Display", video: "Vídeo" };
export const METRIC_LABEL: Record<MetricName, string> = { ctr: "CTR", viewability: "Visibilidad", vtr: "VTR" };

const MESSAGE_BY_CODE: Record<string, string> = {
  validation_error: "El valor debe ser un porcentaje de 0 a 100 con dos decimales como máximo.",
  metric_not_evaluated: "Esa métrica no se evalúa en esta línea: guarda solo las que se muestran.",
  campaign_line_not_found: "La línea ya no existe en la campaña. Cierra el diálogo y ábrelo de nuevo.",
  campaign_not_found: "La campaña ya no existe.",
};

export const GENERIC_SETTING_ERROR = "No se pudo guardar. Inténtalo de nuevo más tarde.";

/** The Spanish message of a refused value, from the backend's code; its own text is never shown. */
export function settingErrorMessage(code: string | undefined): string {
  return (code === undefined ? undefined : MESSAGE_BY_CODE[code]) ?? GENERIC_SETTING_ERROR;
}
