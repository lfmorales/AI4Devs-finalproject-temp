"use client";

import { useId, useState } from "react";

import type { ApiError } from "@/lib/api/client";
import type { ResolvedValue, SettingRow } from "@/lib/api/targets";
import { formatPercent } from "@/lib/format/decimal";
import { formatMoment } from "@/lib/format/moment";
import { sourceLabel } from "@/lib/format/setting-source";
import { INHERIT_LABEL, INITIAL_VALUE_AUTHOR, NO_OWN_VALUE, settingErrorMessage } from "./messages";

interface SettingBlockProps {
  /** The block's accessible name and heading. */
  title: string;
  inForce: SettingRow | null;
  /** Every row recorded, latest first. */
  history: readonly SettingRow[];
  /** What a line takes, with the level that gave it; leave it out for a default or a campaign value. */
  resolved?: ResolvedValue | null;
  /** Operations records the values; finance only reads them. */
  canEdit: boolean;
  /** «Volver al valor heredado» exists for a campaign or a line, never for a default. */
  allowInherit: boolean;
  /** Records the text typed, or null for «Volver al valor heredado»; rejects with the API's error. */
  onSave: (value: string | null) => Promise<void>;
  /** A 401 or a 403: the page shows its own screen for them. */
  onBlocked: (kind: "unauthenticated" | "forbidden") => void;
  /** A save is in flight somewhere on the screen. */
  busy?: boolean;
}

function valueText(row: SettingRow): string {
  return row.value === null ? INHERIT_LABEL : formatPercent(row.value);
}

function historyLine(row: SettingRow, inForce: boolean): string {
  const author = row.created_by_name ?? INITIAL_VALUE_AUTHOR;
  return `${valueText(row)} · ${author} · ${formatMoment(row.created_at)}${inForce ? " · En vigor" : ""}`;
}

/**
 * One value of the alert settings: what is in force (or what the line takes and from which level), its history by
 * name and, for operations, the form that records it. The percentages are the API's text and are never computed.
 */
export function SettingBlock({
  title, inForce, history, resolved, canEdit, allowInherit, onSave, onBlocked, busy = false,
}: SettingBlockProps) {
  const inputId = useId();
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const hasOwnValue = inForce !== null && inForce.value !== null;

  function save(value: string | null) {
    setSaving(true);
    setError(null);
    onSave(value)
      .then(() => setText(""))
      .catch((caught: unknown) => {
        const failure = caught as Partial<ApiError>;
        if (failure.kind === "unauthenticated" || failure.kind === "forbidden") onBlocked(failure.kind);
        else setError(settingErrorMessage(failure.code));
      })
      .finally(() => setSaving(false));
  }

  return (
    <section aria-label={title} className="costs-part">
      <h3>{title}</h3>
      {resolved !== undefined && (
        <p>
          {resolved === null ? "Sin valor aplicado" : `Valor aplicado: ${formatPercent(resolved.value)} · ${sourceLabel(resolved.source)}`}
        </p>
      )}
      {resolved === undefined && hasOwnValue && <p>En vigor: {formatPercent(inForce?.value ?? null)}</p>}
      {!hasOwnValue && <p>{NO_OWN_VALUE}</p>}
      {history.length > 0 && (
        <ul aria-label="Historial">
          {history.map((row, index) => <li key={row.id}>{historyLine(row, index === 0)}</li>)}
        </ul>
      )}
      {canEdit && (
        <div className="form-field">
          <label htmlFor={inputId}>Valor (%)</label>
          <input id={inputId} type="text" inputMode="decimal" value={text} onChange={(event) => setText(event.target.value)} />
          <button type="button" className="btn-primary" disabled={text.trim() === "" || saving || busy} onClick={() => save(text.trim())}>
            Guardar
          </button>
          {allowInherit && hasOwnValue && (
            <button type="button" disabled={saving || busy} onClick={() => save(null)}>{INHERIT_LABEL}</button>
          )}
        </div>
      )}
      {error !== null && <div role="alert" className="notice notice-error">{error}</div>}
    </section>
  );
}
