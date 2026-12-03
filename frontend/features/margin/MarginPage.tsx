"use client";

import { useId, useState } from "react";

import { namesAreMasked } from "@/features/linking/AdformName";
import { billingPath, getBilling, type BillingResponse } from "@/lib/api/billing";
import { closeMonth, getMargin, marginPath, type MarginResponse } from "@/lib/api/margin";
import { browserApiClient } from "@/lib/api/browser-client";
import type { ApiError } from "@/lib/api/client";
import { useApiCall } from "@/lib/api/useApiCall";
import { useReportForbidden } from "@/lib/auth/ForbiddenPages";
import { useHasAnyRole } from "@/lib/auth/RolesContext";
import { AccessDeniedPage } from "@/lib/components/AccessDeniedPage";
import { SessionExpiredPage } from "@/lib/components/SessionExpiredPage";
import { CloseMonthDialog } from "./CloseMonthDialog";
import { hasActiveFilter, NO_FILTERS, toFilters, type FilterFields } from "./filters";
import { MarginTree } from "./MarginTree";
import { closedFlightsMessage, closingErrorMessage, closingsMessage, monthNames, PENDING_REVIEW_REASON } from "./messages";

const NOTHING_TO_CLOSE = "No hay flights pendientes de cierre en este mes";
const REMOVE_CAMPAIGN_FILTER = "Quita el filtro de campaña para cerrar el mes";
const NOTICE = "Las cifras provisionales pueden cambiar hasta el cierre del mes";

interface CampaignOption {
  id: number;
  name: string;
}

/** Whether any flight of the margin the API returned is waiting to be closed; only the state it reports is read. */
function hasPendingClose(margin: MarginResponse): boolean {
  return margin.campaigns.some((campaign) =>
    campaign.lines.some((line) => line.flights.some((flight) => flight.state === "pending_close")),
  );
}

/** Whether the billing read reports a campaign of the month in progress or pending review: only its states are read. */
function hasCampaignNotReviewed(billing: BillingResponse): boolean {
  return billing.campaigns.some((campaign) => campaign.review_state === "in_progress" || campaign.review_state === "pending_review");
}

type Outcome = { kind: "success"; lines: string[] } | { kind: "error"; text: string };

/** The margin per campaign, line and flight, with its filters and the closing of a month. */
export function MarginPage() {
  const [fields, setFields] = useState<FilterFields>(NO_FILTERS);
  const [reloads, setReloads] = useState(0);
  const [offeredFrom, setOfferedFrom] = useState<MarginResponse | null>(null);
  const [dialogOpen, setDialogOpen] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [outcome, setOutcome] = useState<Outcome | null>(null);
  const [blocked, setBlocked] = useState<"forbidden" | "unauthenticated" | null>(null);
  const yearId = useId();
  const monthId = useId();
  const campaignId = useId();
  const hintId = useId();
  const nothingToCloseId = useId();
  const campaignFilterId = useId();
  const pendingReviewId = useId();

  const canClose = useHasAnyRole("operations", "finance");
  // Operations records the costs of a campaign; finance reads them in the same dialog.
  const canEditCosts = useHasAnyRole("operations");
  // The same role records the targets and thresholds of a campaign in its dialog; finance reads them.
  const canEditTargets = canEditCosts;

  const filters = toFilters(fields);
  const marginKey = marginPath(filters);
  const { state } = useApiCall(`${marginKey}#${reloads}`, (client) => getMargin(client, filters));
  // The last margin read with these filters stays on screen while it is read again (after a cost or a closing), so
  // that the open campaigns and the costs dialog are not taken down by the loading notice. Adjusted while rendering.
  const [lastRead, setLastRead] = useState<{ key: string; data: MarginResponse } | null>(null);
  if (state.status === "ready" && lastRead?.data !== state.data) setLastRead({ key: marginKey, data: state.data });
  const kept = state.status === "loading" && lastRead !== null && lastRead.key === marginKey ? lastRead.data : null;
  const shown = state.status === "ready" ? state.data : kept;
  const target = filters.year !== undefined && filters.month !== undefined ? { year: filters.year, month: filters.month } : null;
  // The closing waits for every campaign of the month to be reviewed: the billing read says which are not.
  const reviewMonth = canClose ? target : null;
  const { state: review } = useApiCall(
    `${reviewMonth === null ? "no-review" : billingPath(reviewMonth)}#${reloads}`,
    (client) => (reviewMonth === null ? Promise.resolve(null) : getBilling(client, reviewMonth)),
  );

  // The campaigns on offer are those of the last margin loaded without a campaign filter, so that choosing one
  // does not hide the others (it is used for nothing else). Adjusted while rendering (not in an effect) so the first screen already has them.
  if (state.status === "ready" && filters.campaignId === undefined && state.data !== offeredFrom) {
    setOfferedFrom(state.data);
  }
  const options: CampaignOption[] = (offeredFrom?.campaigns ?? []).map((campaign) => ({ id: campaign.campaign_id, name: campaign.name }));

  const forbidden = state.status === "forbidden" || blocked === "forbidden";
  useReportForbidden("/margin", forbidden);

  if (state.status === "unauthenticated" || blocked === "unauthenticated") return <SessionExpiredPage />;
  if (forbidden) return <AccessDeniedPage message="No tienes permiso para ver el margen." />;

  const masked = namesAreMasked();
  // Closing acts on the whole month, so a campaign filter, which narrows the flights loaded, rules it out.
  const campaignFiltered = filters.campaignId !== undefined;
  const nothingToClose = !campaignFiltered && target !== null && (state.status !== "ready" || !hasPendingClose(state.data));
  const reviewKnown = review.status === "ready" && review.data !== null;
  const pendingReview = !campaignFiltered && !nothingToClose && review.status === "ready" && review.data !== null
    && hasCampaignNotReviewed(review.data);

  async function confirmClosing() {
    if (target === null) return;
    setSubmitting(true);
    try {
      const result = await closeMonth(browserApiClient(), target);
      setDialogOpen(false);
      const lines = [closedFlightsMessage(result.closed, target)];
      if (result.closed === 0 && result.already_closed > 0) lines.push(`Ya estaban cerrados: ${result.already_closed}`);
      const closings = closingsMessage(result.closings, target);
      if (closings !== null) lines.push(closings);
      setOutcome({ kind: "success", lines });
      setReloads((count) => count + 1);
    } catch (caught) {
      setDialogOpen(false);
      const error = caught as Partial<ApiError>;
      if (error.kind === "unauthenticated") setBlocked("unauthenticated");
      else if (error.kind === "forbidden") setBlocked("forbidden");
      else setOutcome({ kind: "error", text: closingErrorMessage(error.code, error.message, target) });
    } finally {
      setSubmitting(false);
    }
  }

  return (
    <div>
      <h1>Margen</h1>
      <p className="notice notice-info">{NOTICE}</p>

      <div className="filters">
        <div>
          <label htmlFor={yearId}>Año</label>
          <input
            id={yearId}
            type="text"
            inputMode="numeric"
            maxLength={4}
            value={fields.yearText}
            onChange={(event) => setFields({ ...fields, yearText: event.target.value })}
          />
        </div>
        <div>
          <label htmlFor={monthId}>Mes</label>
          <select id={monthId} value={fields.month} onChange={(event) => setFields({ ...fields, month: event.target.value })}>
            <option value="">Todos</option>
            {monthNames().map((name, index) => <option key={name} value={String(index + 1)}>{name}</option>)}
          </select>
        </div>
        <div>
          <label htmlFor={campaignId}>Campaña</label>
          <select id={campaignId} value={fields.campaign} onChange={(event) => setFields({ ...fields, campaign: event.target.value })}>
            <option value="">Todas</option>
            {options.map((option) => (
              <option key={option.id} value={String(option.id)}>{masked ? `Campaña ${option.id}` : option.name}</option>
            ))}
          </select>
        </div>
        <button type="button" disabled={!hasActiveFilter(fields)} onClick={() => setFields(NO_FILTERS)}>Limpiar filtros</button>
        {canClose && (
          <div>
            <button
              type="button"
              className="btn-primary"
              disabled={target === null || campaignFiltered || nothingToClose || !reviewKnown || pendingReview || submitting}
              aria-describedby={
                campaignFiltered ? campaignFilterId
                  : target === null ? hintId
                    : nothingToClose ? nothingToCloseId
                      : pendingReview ? pendingReviewId : undefined
              }
              onClick={() => setDialogOpen(true)}
            >
              Cerrar mes
            </button>
            {campaignFiltered && <p id={campaignFilterId} className="hint">{REMOVE_CAMPAIGN_FILTER}</p>}
            {!campaignFiltered && target === null && <p id={hintId} className="hint">Elige año y mes para cerrar un mes</p>}
            {nothingToClose && <p id={nothingToCloseId} className="hint">{NOTHING_TO_CLOSE}</p>}
            {pendingReview && <p id={pendingReviewId} className="hint">{PENDING_REVIEW_REASON}</p>}
          </div>
        )}
      </div>

      {outcome?.kind === "success" && (
        <div role="status" className="notice notice-success">
          {outcome.lines.map((line) => <p key={line}>{line}</p>)}
        </div>
      )}
      {outcome?.kind === "error" && <div role="alert" className="notice notice-error">{outcome.text}</div>}

      {state.status === "loading" && kept === null && <div role="status" className="notice notice-info">Cargando margen…</div>}
      {state.status === "error" && (
        <div role="alert" className="notice notice-error">
          No se pudo cargar el margen. Inténtalo de nuevo más tarde.
        </div>
      )}
      {shown !== null && shown.campaigns.length === 0 && (
        <div className="empty-state">
          <p>No hay margen para el periodo elegido</p>
        </div>
      )}
      {shown !== null && shown.campaigns.length > 0 && (
        <MarginTree
          margin={shown} canEditCosts={canEditCosts} onCostsChanged={() => setReloads((count) => count + 1)}
          canEditTargets={canEditTargets} onTargetsChanged={() => setReloads((count) => count + 1)} onBlocked={setBlocked}
        />
      )}

      {dialogOpen && target !== null && (
        <CloseMonthDialog target={target} submitting={submitting} onConfirm={() => void confirmClosing()} onCancel={() => setDialogOpen(false)} />
      )}
    </div>
  );
}
