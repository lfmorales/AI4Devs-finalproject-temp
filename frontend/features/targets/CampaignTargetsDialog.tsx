"use client";

import { useState } from "react";

import { browserApiClient } from "@/lib/api/browser-client";
import type { ApiError } from "@/lib/api/client";
import {
  campaignTargetsPath,
  getCampaignTargets,
  recordCampaignTargetMargin,
  recordCampaignThreshold,
  recordMeasurement,
  type CampaignValues,
} from "@/lib/api/targets";
import { useApiCall } from "@/lib/api/useApiCall";
import { Modal } from "@/lib/components/Modal";
import { formatMoment } from "@/lib/format/moment";
import { DIALOG_TITLE, KIND_LABEL, METRIC_LABEL, settingErrorMessage } from "./messages";
import { SettingBlock } from "./SettingBlock";

interface CampaignTargetsDialogProps {
  campaignId: number;
  /** Operations records the values; finance only reads them. */
  canEdit: boolean;
  /** A value was recorded: the margin, if it is on screen, is read again. */
  onChanged?: () => void;
  onClose: () => void;
  /** A 401 or a 403: the page shows its own screen for them. */
  onBlocked: (kind: "unauthenticated" | "forbidden") => void;
}

/** The measurement flag in force and its history by name, and for operations the button that sets it or removes it. */
function Measurement({ values, canEdit, busy, onSet }: {
  values: CampaignValues["measurement"];
  canEdit: boolean;
  busy: boolean;
  onSet: (measurement: boolean) => void;
}) {
  return (
    <section aria-label="Medición" className="costs-part">
      <h3>Medición</h3>
      <p>{values.in_force ? "Es una campaña de medición" : "No es una campaña de medición"}</p>
      {values.history.length > 0 && (
        <ul aria-label="Historial">
          {values.history.map((row, index) => (
            <li key={row.id}>
              {`${row.measurement ? "Marcada" : "Sin marca"} · ${row.created_by_name} · ${formatMoment(row.created_at)}${index === 0 ? " · En vigor" : ""}`}
            </li>
          ))}
        </ul>
      )}
      {canEdit && (
        <button type="button" disabled={busy} onClick={() => onSet(!values.in_force)}>
          {values.in_force ? "Quitar la marca de medición" : "Marcar como campaña de medición"}
        </button>
      )}
    </section>
  );
}

/** «Objetivos y avisos de la campaña»: the campaign's target margin, thresholds and measurement flag and, for each
 * line, what it takes and from which level, each with its history by name, and the forms of operations. The server
 * validates and resolves every value, so the dialog computes nothing and stays open while the margin is read again. */
export function CampaignTargetsDialog({ campaignId, canEdit, onChanged, onClose, onBlocked }: CampaignTargetsDialogProps) {
  const [reads, setReads] = useState(0);
  const [saving, setSaving] = useState(false);
  const [measurementError, setMeasurementError] = useState<string | null>(null);
  const { state } = useApiCall(`${campaignTargetsPath(campaignId)}#${reads}`, (client) => getCampaignTargets(client, campaignId));
  // The values read before stay on screen while they are read again after a save, so no typed text is lost.
  const [lastRead, setLastRead] = useState<CampaignValues | null>(null);
  if (state.status === "ready" && lastRead !== state.data) setLastRead(state.data);
  const values = state.status === "ready" ? state.data : lastRead;

  /** Records a value, then reads again; a failure goes back to the block that asked, which shows it. */
  async function record(write: () => Promise<unknown>): Promise<void> {
    setSaving(true);
    try {
      await write();
      setReads((count) => count + 1);
      onChanged?.();
    } finally {
      setSaving(false);
    }
  }

  /** The measurement flag has no block of its own to show a refusal, so the dialog does. */
  function setMeasurement(measurement: boolean) {
    setMeasurementError(null);
    record(() => recordMeasurement(browserApiClient(), campaignId, measurement)).catch((caught: unknown) => {
      const failure = caught as Partial<ApiError>;
      if (failure.kind === "unauthenticated" || failure.kind === "forbidden") onBlocked(failure.kind);
      else setMeasurementError(settingErrorMessage(failure.code));
    });
  }

  const client = browserApiClient;
  return (
    <Modal title={DIALOG_TITLE} closable={!saving} onClose={onClose}>
      {state.status === "loading" && values === null && <p role="status">Cargando objetivos y avisos…</p>}
      {(state.status === "error" || state.status === "forbidden" || state.status === "unauthenticated") && values === null && (
        <p role="alert" className="notice notice-error">No se pudieron cargar los valores. Inténtalo de nuevo más tarde.</p>
      )}
      {values !== null && (
        <>
          <Measurement values={values.measurement} canEdit={canEdit} busy={saving} onSet={setMeasurement} />
          {measurementError !== null && <div role="alert" className="notice notice-error">{measurementError}</div>}
          <SettingBlock
            title="Margen objetivo de la campaña" inForce={values.target_margin.in_force} history={values.target_margin.history}
            canEdit={canEdit} allowInherit busy={saving} onBlocked={onBlocked}
            onSave={(value) => record(() => recordCampaignTargetMargin(client(), campaignId, null, value))}
          />
          {values.thresholds.map((entry) => (
            <SettingBlock
              key={`${entry.format_kind}-${entry.metric}`}
              title={`Umbral de la campaña · ${KIND_LABEL[entry.format_kind]} · ${METRIC_LABEL[entry.metric]}`}
              inForce={entry.in_force} history={entry.history} canEdit={canEdit} allowInherit busy={saving} onBlocked={onBlocked}
              onSave={(value) => record(() => recordCampaignThreshold(client(), campaignId, { kind: entry.format_kind }, entry.metric, value))}
            />
          ))}
          {values.lines.map((line) => (
            <section key={line.campaign_line_id} aria-label={`Línea ${line.line_number} · ${line.channel}`} className="costs-part">
              <h3>{`Línea ${line.line_number} · ${line.channel}`}</h3>
              <SettingBlock
                title={`Margen objetivo de la línea ${line.line_number}`} inForce={line.target_margin.in_force}
                history={line.target_margin.history} resolved={line.target_margin.resolved} canEdit={canEdit} allowInherit
                busy={saving} onBlocked={onBlocked}
                onSave={(value) => record(() => recordCampaignTargetMargin(client(), campaignId, line.campaign_line_id, value))}
              />
              {line.thresholds.map((threshold) => (
                <SettingBlock
                  key={threshold.metric} title={`Umbral de la línea ${line.line_number} · ${METRIC_LABEL[threshold.metric]}`}
                  inForce={threshold.in_force} history={threshold.history} resolved={threshold.resolved} canEdit={canEdit}
                  allowInherit busy={saving} onBlocked={onBlocked}
                  onSave={(value) => record(() => recordCampaignThreshold(client(), campaignId, { lineId: line.campaign_line_id }, threshold.metric, value))}
                />
              ))}
            </section>
          ))}
        </>
      )}
      <div className="dialog-actions">
        <button type="button" disabled={saving} onClick={onClose}>Cerrar</button>
      </div>
    </Modal>
  );
}
