"use client";

import { useId, useState, type ReactNode } from "react";

import { browserApiClient } from "@/lib/api/browser-client";
import type { ApiError } from "@/lib/api/client";
import {
  campaignCostsPath,
  getCampaignCosts,
  recordExtraCost,
  recordFixedCost,
  recordRebateException,
  type CampaignCosts,
  type ExtraCostItem,
  type FixedCostItem,
  type RebateExceptionItem,
  type RebateExceptionMode,
} from "@/lib/api/margin";
import { useApiCall } from "@/lib/api/useApiCall";
import { Modal } from "@/lib/components/Modal";
import { formatMoney, formatQuantity } from "@/lib/format/decimal";
import { formatMoment } from "@/lib/format/moment";
import {
  monthKey,
  NEW_EXCEPTION,
  NEW_EXTRA_COST,
  NEW_FIXED_COST,
  toExceptionRequest,
  toExtraCostRequest,
  toFixedCostRequest,
  type CampaignMonth,
  type ExceptionFields,
  type ExtraCostFields,
  type FixedCostFields,
} from "./costs-form";
import {
  CAMPAIGN_COSTS_LABEL,
  costErrorMessage,
  exceptionLabel,
  EXTRA_COST_HELP,
  monthOfYear,
  NO_EXCEPTION,
  NO_EXTRA_COST,
  NO_FIXED_COST,
} from "./messages";

interface CostsDialogProps {
  campaignId: number;
  /** The months of the campaign's flights: a fixed cost is recorded for one of them. */
  months: readonly CampaignMonth[];
  /** Operations records the costs; finance only reads them. */
  canEdit: boolean;
  /** A cost was recorded: the margin is read again. */
  onChanged: () => void;
  onClose: () => void;
  /** A 401 or a 403: the page shows its own screen for them. */
  onBlocked: (kind: "unauthenticated" | "forbidden") => void;
}

const MODE_LABEL: Record<RebateExceptionMode, string> = {
  schedule: "Según escala",
  none: "Sin extraprima",
  fixed_rate: "Tasa fija",
};
const MODE_ORDER: readonly RebateExceptionMode[] = ["schedule", "none", "fixed_rate"];

function author(item: { created_by_name: string; created_at: string }): string {
  return `${item.created_by_name} · ${formatMoment(item.created_at)}`;
}

function rateText(rate: string): string {
  return `${formatQuantity(rate)} € por mil impresiones`;
}

function fixedLine(item: FixedCostItem, inForce: boolean): string {
  return `${formatMoney(item.amount)} · ${item.concept} · ${author(item)}${inForce ? " · En vigor" : ""}`;
}

function extraLine(item: ExtraCostItem, inForce: boolean): string {
  return `${rateText(item.rate_per_thousand)} · ${item.concept} · ${author(item)}${inForce ? " · En vigor" : ""}`;
}

function exceptionLine(item: RebateExceptionItem, inForce: boolean): string {
  return `${exceptionLabel(item)} · ${item.reason} · ${author(item)}${inForce ? " · En vigor" : ""}`;
}

/** A part of the dialog, named by its heading. */
function Part({ title, children }: { title: string; children: ReactNode }) {
  const headingId = useId();
  return (
    <section aria-labelledby={headingId} className="costs-part">
      <h3 id={headingId}>{title}</h3>
      {children}
    </section>
  );
}

/** What the server lists, latest first: nothing here is computed. */
function CostsRead({ costs }: { costs: CampaignCosts }) {
  const exceptionInForce = costs.rebate_exception.in_force;
  return (
    <>
      <Part title="Coste fijo por mes">
        {costs.fixed_costs.length === 0 && <p>{NO_FIXED_COST}</p>}
        {costs.fixed_costs.map((month) => (
          <div key={`${month.year}-${month.month}`}>
            <p>{monthOfYear(month.year, month.month)}: {formatMoney(month.in_force.amount)}</p>
            <ul>{month.history.map((item, index) => <li key={item.id}>{fixedLine(item, index === 0)}</li>)}</ul>
          </div>
        ))}
      </Part>
      <Part title="Coste extra">
        {costs.extra_cost.in_force === null
          ? <p>{NO_EXTRA_COST}</p>
          : <p>En vigor: {rateText(costs.extra_cost.in_force.rate_per_thousand)}</p>}
        {costs.extra_cost.history.length > 0 && (
          <ul>{costs.extra_cost.history.map((item, index) => <li key={item.id}>{extraLine(item, index === 0)}</li>)}</ul>
        )}
      </Part>
      <Part title="Excepción de extraprima">
        {exceptionInForce === null ? <p>{NO_EXCEPTION}</p> : <p>En vigor: {exceptionLabel(exceptionInForce)}</p>}
        {costs.rebate_exception.history.length > 0 && (
          <ul>
            {costs.rebate_exception.history.map((item, index) => (
              <li key={item.id}>{exceptionLine(item, index === 0 && exceptionInForce !== null)}</li>
            ))}
          </ul>
        )}
      </Part>
    </>
  );
}

type Save = () => Promise<unknown>;

interface FormsProps {
  campaignId: number;
  months: readonly CampaignMonth[];
  saving: boolean;
  onSave: (save: Save) => void;
}

/** The three forms of operations. Each sends text; the server validates and prices. */
function CostForms({ campaignId, months, saving, onSave }: FormsProps) {
  const [fixed, setFixed] = useState<FixedCostFields>(NEW_FIXED_COST);
  const [extra, setExtra] = useState<ExtraCostFields>(NEW_EXTRA_COST);
  const [exception, setException] = useState<ExceptionFields>(NEW_EXCEPTION);
  const ids = {
    month: useId(), amount: useId(), fixedConcept: useId(), rate: useId(), help: useId(), extraConcept: useId(),
    mode: useId(), percent: useId(), counts: useId(), reason: useId(),
  };
  const fixedRequest = toFixedCostRequest(fixed, months);
  const extraRequest = toExtraCostRequest(extra);
  const exceptionRequest = toExceptionRequest(exception);

  return (
    <div className="costs-forms">
      <Part title="Registrar el coste fijo de un mes">
        <div className="form-field">
          <label htmlFor={ids.month}>Mes del coste fijo</label>
          <select id={ids.month} value={fixed.monthKey} onChange={(event) => setFixed({ ...fixed, monthKey: event.target.value })}>
            <option value="">Elige un mes</option>
            {months.map((month) => (
              <option key={monthKey(month)} value={monthKey(month)}>{monthOfYear(month.year, month.month)}</option>
            ))}
          </select>
        </div>
        <div className="form-field">
          <label htmlFor={ids.amount}>Importe (€)</label>
          <input id={ids.amount} type="text" inputMode="decimal" value={fixed.amount}
            onChange={(event) => setFixed({ ...fixed, amount: event.target.value })} />
        </div>
        <div className="form-field">
          <label htmlFor={ids.fixedConcept}>Concepto del coste fijo</label>
          <input id={ids.fixedConcept} type="text" required value={fixed.concept}
            onChange={(event) => setFixed({ ...fixed, concept: event.target.value })} />
        </div>
        <button type="button" className="btn-primary" disabled={fixedRequest === null || saving}
          onClick={() => fixedRequest !== null && onSave(async () => {
            await recordFixedCost(browserApiClient(), campaignId, fixedRequest);
            setFixed(NEW_FIXED_COST);
          })}>
          Guardar coste fijo
        </button>
      </Part>

      <Part title="Registrar el coste extra">
        <div className="form-field">
          <label htmlFor={ids.rate}>Tarifa (€ por mil impresiones)</label>
          <input id={ids.rate} type="text" inputMode="decimal" aria-describedby={ids.help} value={extra.rate}
            onChange={(event) => setExtra({ ...extra, rate: event.target.value })} />
          <p id={ids.help} className="hint">{EXTRA_COST_HELP}</p>
        </div>
        <div className="form-field">
          <label htmlFor={ids.extraConcept}>Concepto del coste extra</label>
          <input id={ids.extraConcept} type="text" required value={extra.concept}
            onChange={(event) => setExtra({ ...extra, concept: event.target.value })} />
        </div>
        <button type="button" className="btn-primary" disabled={extraRequest === null || saving}
          onClick={() => extraRequest !== null && onSave(async () => {
            await recordExtraCost(browserApiClient(), campaignId, extraRequest);
            setExtra(NEW_EXTRA_COST);
          })}>
          Guardar coste extra
        </button>
      </Part>

      <Part title="Registrar la excepción de extraprima">
        <div className="form-field">
          <label htmlFor={ids.mode}>Modo</label>
          <select id={ids.mode} value={exception.mode}
            onChange={(event) => setException({ ...exception, mode: event.target.value as RebateExceptionMode })}>
            {MODE_ORDER.map((mode) => <option key={mode} value={mode}>{MODE_LABEL[mode]}</option>)}
          </select>
        </div>
        {exception.mode === "fixed_rate" && (
          <div className="form-field">
            <label htmlFor={ids.percent}>Tasa fija (%)</label>
            <input id={ids.percent} type="text" inputMode="decimal" value={exception.percent}
              onChange={(event) => setException({ ...exception, percent: event.target.value })} />
          </div>
        )}
        {exception.mode !== "schedule" && (
          <div className="form-field">
            <input id={ids.counts} type="checkbox" checked={exception.counts}
              onChange={(event) => setException({ ...exception, counts: event.target.checked })} />
            <label htmlFor={ids.counts}>Suma al contador anual de extraprima</label>
          </div>
        )}
        <div className="form-field">
          <label htmlFor={ids.reason}>Motivo de la excepción</label>
          <input id={ids.reason} type="text" required value={exception.reason}
            onChange={(event) => setException({ ...exception, reason: event.target.value })} />
        </div>
        <button type="button" className="btn-primary" disabled={exceptionRequest === null || saving}
          onClick={() => exceptionRequest !== null && onSave(async () => {
            await recordRebateException(browserApiClient(), campaignId, exceptionRequest);
            setException(NEW_EXCEPTION);
          })}>
          Guardar excepción
        </button>
      </Part>
    </div>
  );
}

/** «Costes de la campaña»: the fixed cost of each month, the extra rate and the rebate exception, each with its history
 * by name, and the forms of operations. The server computes every figure: the margin read again shows them. */
export function CostsDialog({ campaignId, months, canEdit, onChanged, onClose, onBlocked }: CostsDialogProps) {
  const [reads, setReads] = useState(0);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { state } = useApiCall(`${campaignCostsPath(campaignId)}#${reads}`, (client) => getCampaignCosts(client, campaignId));

  function save(write: Save) {
    setSaving(true);
    setError(null);
    write()
      .then(() => {
        setReads((count) => count + 1);
        onChanged();
      })
      .catch((caught: unknown) => {
        const failure = caught as Partial<ApiError>;
        if (failure.kind === "unauthenticated" || failure.kind === "forbidden") onBlocked(failure.kind);
        else setError(costErrorMessage(failure.code));
      })
      .finally(() => setSaving(false));
  }

  return (
    <Modal title={CAMPAIGN_COSTS_LABEL} closable={!saving} onClose={onClose}>
      {state.status === "loading" && <p role="status">Cargando costes…</p>}
      {(state.status === "error" || state.status === "forbidden" || state.status === "unauthenticated") && (
        <p role="alert" className="notice notice-error">No se pudieron cargar los costes. Inténtalo de nuevo más tarde.</p>
      )}
      {state.status === "ready" && <CostsRead costs={state.data} />}
      {canEdit && state.status === "ready" && (
        <CostForms campaignId={campaignId} months={months} saving={saving} onSave={save} />
      )}
      {error !== null && <div role="alert" className="notice notice-error">{error}</div>}
      <div className="dialog-actions">
        <button type="button" disabled={saving} onClick={onClose}>Cerrar</button>
      </div>
    </Modal>
  );
}
