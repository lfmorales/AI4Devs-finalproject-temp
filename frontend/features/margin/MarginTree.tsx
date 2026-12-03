import { useId, useState } from "react";

import { AdformName } from "@/features/linking/AdformName";
import { CampaignTargetsDialog } from "@/features/targets/CampaignTargetsDialog";
import { DIALOG_TITLE as TARGETS_DIALOG_LABEL } from "@/features/targets/messages";
import type {
  CampaignMargin,
  DeliveryChange,
  FlightMargin,
  FlightState,
  LineMargin,
  MarginResponse,
} from "@/lib/api/margin";
import { formatMoney, formatPercent, formatQuantity } from "@/lib/format/decimal";
import { sourceLabel } from "@/lib/format/setting-source";
import { metricLabel, type DeliveryMetric } from "@/lib/format/delivery-metric";
import { formatInteger } from "@/lib/format/integer";
import { CostsDialog } from "./CostsDialog";
import { monthKey, type CampaignMonth } from "./costs-form";
import { Figures } from "./Figures";
import { TotalsFlags } from "./Flags";
import {
  ADJUSTED_LABEL,
  BEFORE_PLATFORM_COST_LABEL,
  BELOW_TARGET_HELP,
  BELOW_TARGET_LABEL,
  BILLING_HELP,
  CAMPAIGN_COSTS_LABEL,
  DATA_COST_HELP,
  DATA_COST_LABEL,
  DELIVERY_CHANGED_HELP,
  DELIVERY_CHANGED_LABEL,
  DELIVERY_CHANGE_NOTE,
  EXTRA_COST_LABEL,
  FIXED_COST_LABEL,
  GROSS_DIFFERS_HELP,
  GROSS_DIFFERS_LABEL,
  GROSS_LABEL,
  MEASUREMENT_LABEL,
  NOT_EVALUATED_LABEL,
  PROVISIONAL_LABEL,
  TARGET_LABEL,
  adjustedHelp,
  billingLabel,
  daysLegend,
  deliveryLegend,
  exceptionLabel,
  hasCampaignCosts,
  hasExtraRate,
  isAdjusted,
  saleLabel,
} from "./messages";

const STATE_LABEL: Record<FlightState, string> = {
  closed: "Cerrado",
  pending_close: "Pendiente de cierre",
  running: "En curso (provisional)",
};

const STATE_CLASS: Record<FlightState, string> = {
  closed: "tag",
  pending_close: "tag tag-warning",
  running: "tag tag-info",
};

const SCOPE_LABEL: Record<string, string> = { national: "Nacional", international: "Internacional" };

/** Whether a level holds a running flight, read from the states the server reported: its billing is then to date. */
function lineRuns(line: LineMargin): boolean {
  return line.flights.some((flight) => flight.state === "running");
}

function campaignRuns(campaign: CampaignMargin): boolean {
  return campaign.lines.some(lineRuns);
}

function twoDigits(month: number): string {
  return month < 10 ? `0${month}` : `${month}`;
}

/** A warning of a flight, with what to check as its accessible description. */
function Warning({ label, help, className }: { label: string; help: string; className: string }) {
  const helpId = useId();
  return (
    <>
      <span className={className} aria-describedby={helpId} title={help}>{label}</span>
      <span id={helpId} hidden>{help}</span>
    </>
  );
}

/** What changed after the closing, as the server computed it: the current margin and each difference. */
function DeliveryChangeDetail(
  { change, metric, extraRate }: { change: DeliveryChange; metric: DeliveryMetric; extraRate: boolean },
) {
  const entries: [string, string][] = [
    ["Margen informativo", formatMoney(change.current_margin)],
    ["Diferencia de margen", formatMoney(change.margin_difference)],
    ["Diferencia de entrega", `${formatQuantity(change.delivered_difference)} ${metricLabel(metric)}`],
    ["Diferencia de impresiones", formatInteger(change.delivered_impressions_difference)],
    ["Diferencia de coste de medios", formatMoney(change.media_cost_difference)],
  ];
  if (change.reported_revenue_difference !== null) {
    entries.push(["Diferencia de ingreso comunicado", formatMoney(change.reported_revenue_difference)]);
  }
  if (change.buyer_spend_difference !== null) {
    entries.push(["Diferencia de gasto del comprador", formatMoney(change.buyer_spend_difference)]);
  }
  if (change.billable_difference !== null) {
    entries.push(["Diferencia de volumen facturable", `${formatQuantity(change.billable_difference)} ${metricLabel(metric)}`]);
  }
  if (change.billing_difference !== null) {
    entries.push(["Diferencia de facturación", formatMoney(change.billing_difference)]);
  }
  if (extraRate) entries.push(["Diferencia de coste extra", formatMoney(change.extra_cost_difference)]);
  return (
    <span className="delivery-change">
      {entries.map(([label, value]) => (
        <span key={label} className="change-figure">
          <span className="change-label">{label}</span>{" "}
          <span className="change-value">{value}</span>
        </span>
      ))}
      <span className="change-note">{DELIVERY_CHANGE_NOTE}</span>
    </span>
  );
}

/**
 * What the server decided about a flight against its target: the target with its source, «Bajo objetivo» (marked
 * provisional while the flight is), or why the flight is not evaluated. Nothing here is compared or computed.
 */
function TargetFlags({ flight }: { flight: FlightMargin }) {
  if (flight.target_check === "measurement_campaign") return <span className="tag tag-info">{MEASUREMENT_LABEL}</span>;
  return (
    <>
      {flight.target_margin_pct !== null && flight.target_margin_source !== null && (
        <span className="tag">{`${TARGET_LABEL} ${formatPercent(flight.target_margin_pct)} · ${sourceLabel(flight.target_margin_source)}`}</span>
      )}
      {flight.target_check === "below_target" && (
        <>
          <Warning label={BELOW_TARGET_LABEL} help={BELOW_TARGET_HELP} className="tag tag-warning" />
          {flight.provisional && <span className="flight-legend">{PROVISIONAL_LABEL}</span>}
        </>
      )}
      {(flight.target_check === "no_target" || flight.target_check === "no_revenue" || flight.target_check === "insufficient_volume") && (
        <span className="tag tag-info">{NOT_EVALUATED_LABEL[flight.target_check]}</span>
      )}
    </>
  );
}

function FlightRow({ flight, showGross, showCosts }: { flight: FlightMargin; showGross: boolean; showCosts: boolean }) {
  const exception = flight.rates.rebate_exception;
  return (
    <tr>
      <td>{twoDigits(flight.period_month)}/{flight.period_year}</td>
      <td>{flight.flight_start} – {flight.flight_end}</td>
      <td>
        <span className={STATE_CLASS[flight.state]}>{STATE_LABEL[flight.state]}</span>
        {flight.state === "running" && (
          <span className="flight-legend">{daysLegend(flight.accrued_days, flight.window_days)}</span>
        )}
      </td>
      <td className="num">{formatMoney(flight.contracted_revenue)}</td>
      <td className="num">{formatMoney(flight.revenue)}</td>
      {showGross && <td className="num">{flight.gross_revenue === null ? "—" : formatMoney(flight.gross_revenue)}</td>}
      <td className="num">{formatMoney(flight.media_cost)}</td>
      <td className="num">
        {formatMoney(flight.rebate)}
        {exception !== null && <>{" "}<span className="flight-legend">{exceptionLabel(exception)}</span></>}
      </td>
      <td className="num">{formatMoney(flight.platform_cost)}</td>
      {showCosts && <td className="num">{formatMoney(flight.extra_cost)}</td>}
      {showCosts && <td className="num">{formatMoney(flight.fixed_cost)}</td>}
      <td className="num">{formatMoney(flight.margin)}</td>
      <td className="num">{formatPercent(flight.margin_pct)}</td>
      <td>
        {flight.below_cost && <span className="tag tag-warning">Margen negativo</span>}
        {flight.below_cost && flight.zero_sale ? " " : null}
        {flight.zero_sale && <span className="tag tag-info">Sin venta</span>}
        {flight.gross_differs_from_buyer_spend && (
          <Warning label={GROSS_DIFFERS_LABEL} help={GROSS_DIFFERS_HELP} className="tag tag-warning" />
        )}
        {flight.data_cost_reported && <Warning label={DATA_COST_LABEL} help={DATA_COST_HELP} className="tag tag-info" />}
        {isAdjusted(flight.billing_basis) && (
          <Warning label={ADJUSTED_LABEL} help={adjustedHelp(flight.billing_basis)} className="tag tag-info" />
        )}
        {flight.delivery_changed && flight.delivery_change !== null && (
          <>
            <Warning label={DELIVERY_CHANGED_LABEL} help={DELIVERY_CHANGED_HELP} className="tag tag-warning" />
            <DeliveryChangeDetail
              change={flight.delivery_change} metric={flight.delivery_metric} extraRate={hasExtraRate(flight.rates)}
            />
          </>
        )}
        <TargetFlags flight={flight} />
        <span className="flight-legend">
          {`${BEFORE_PLATFORM_COST_LABEL} ${formatMoney(flight.margin_before_platform_cost)} · ${formatPercent(flight.margin_before_platform_cost_pct)}`}
        </span>
      </td>
      <td>{deliveryLegend(flight.delivered, flight.contracted_impressions, flight.delivery_metric)}</td>
    </tr>
  );
}

function LineLevel({ campaign, line }: { campaign: CampaignMargin; line: LineMargin }) {
  const helpId = useId();
  // A line has one commitment: a target line names its sale «Venta objetivo» and shows the gross of its flights.
  const target = line.totals.volume_commitment === "target";
  // A line without a cost of its campaign keeps its table: each of its flights would show zero.
  const costs = hasCampaignCosts(line.totals);
  const runs = lineRuns(line);
  return (
    <details className="margin-level margin-line" aria-label={`Línea ${line.line_number} de ${campaign.name}`}>
      <summary className="margin-summary">
        <span className="margin-title">
          Línea {line.line_number} · {line.channel} · {SCOPE_LABEL[line.scope] ?? line.scope}
        </span>
        <TotalsFlags totals={line.totals} />
        <Figures figured={line.totals} includesRunning={runs} />
      </summary>
      <div className="table-scroll">
        <table aria-label={`Flights de la línea ${line.line_number} de ${campaign.name}`} className="compact">
          <thead>
            <tr>
              <th scope="col">Periodo</th>
              <th scope="col">Ventana</th>
              <th scope="col">Estado</th>
              <th scope="col">{saleLabel(line.totals.volume_commitment)}</th>
              <th scope="col" aria-describedby={helpId} title={BILLING_HELP}>{billingLabel(runs)}</th>
              {target && <th scope="col">{GROSS_LABEL}</th>}
              <th scope="col">Coste de medios</th>
              <th scope="col">Rebate</th>
              <th scope="col">Coste de plataforma</th>
              {costs && <th scope="col">{EXTRA_COST_LABEL}</th>}
              {costs && <th scope="col">{FIXED_COST_LABEL}</th>}
              <th scope="col">Margen</th>
              <th scope="col">% de margen</th>
              <th scope="col">Avisos</th>
              <th scope="col">Entrega</th>
            </tr>
          </thead>
          <tbody>
            {line.flights.map((flight) => (
              <FlightRow key={flight.flight_id} flight={flight} showGross={target} showCosts={costs} />
            ))}
          </tbody>
        </table>
        <span id={helpId} hidden>{BILLING_HELP}</span>
      </div>
    </details>
  );
}

/** The months of a campaign's flights, once each, in the order the server listed the flights. */
function campaignMonths(campaign: CampaignMargin): CampaignMonth[] {
  const months: CampaignMonth[] = [];
  for (const flight of campaign.lines.flatMap((line) => line.flights)) {
    const month = { year: flight.period_year, month: flight.period_month };
    if (!months.some((known) => monthKey(known) === monthKey(month))) months.push(month);
  }
  return months.sort((first, second) => monthKey(first).localeCompare(monthKey(second)));
}

interface CostsProps {
  /** Operations records the costs of a campaign; finance only reads them. */
  canEditCosts?: boolean;
  /** A cost was recorded: the margin is read again. */
  onCostsChanged?: () => void;
  /** A 401 or a 403 while reading or writing the costs. */
  onBlocked?: (kind: "unauthenticated" | "forbidden") => void;
  /** Operations records the targets and thresholds of a campaign; finance only reads them. */
  canEditTargets?: boolean;
  /** A target, a threshold or the measurement mark was recorded: the margin is read again. */
  onTargetsChanged?: () => void;
}

function CampaignLevel(
  { campaign, canEditCosts = false, onCostsChanged, onBlocked, canEditTargets = false, onTargetsChanged }:
  { campaign: CampaignMargin } & CostsProps,
) {
  const [costsOpen, setCostsOpen] = useState(false);
  const [targetsOpen, setTargetsOpen] = useState(false);
  return (
    <details className="margin-level margin-campaign" aria-label={`Campaña ${campaign.name}`}>
      <summary className="margin-summary">
        <span className="margin-title"><AdformName name={campaign.name} /></span>
        <TotalsFlags totals={campaign.totals} />
        {campaign.measurement_campaign && <span className="tags"><span className="tag tag-info">{MEASUREMENT_LABEL}</span></span>}
        <Figures figured={campaign.totals} includesRunning={campaignRuns(campaign)} />
      </summary>
      <div className="margin-actions">
        <button type="button" onClick={() => setCostsOpen(true)}>{CAMPAIGN_COSTS_LABEL}</button>
        <button type="button" onClick={() => setTargetsOpen(true)}>{TARGETS_DIALOG_LABEL}</button>
      </div>
      {campaign.lines.map((line) => <LineLevel key={line.campaign_line_id} campaign={campaign} line={line} />)}
      {costsOpen && (
        <CostsDialog
          campaignId={campaign.campaign_id} months={campaignMonths(campaign)} canEdit={canEditCosts}
          onChanged={() => onCostsChanged?.()} onClose={() => setCostsOpen(false)}
          onBlocked={(kind) => onBlocked?.(kind)}
        />
      )}
      {targetsOpen && (
        <CampaignTargetsDialog
          campaignId={campaign.campaign_id} canEdit={canEditTargets} onChanged={() => onTargetsChanged?.()}
          onClose={() => setTargetsOpen(false)} onBlocked={(kind) => onBlocked?.(kind)}
        />
      )}
    </details>
  );
}

/** The totals of the period and, below them, the campaigns, their lines and their flights. */
export function MarginTree({ margin, ...costs }: { margin: MarginResponse } & CostsProps) {
  return (
    <div className="margin-tree">
      <section aria-label="Totales del periodo" className="margin-period">
        <h2>Totales del periodo</h2>
        <div className="margin-summary">
          <TotalsFlags totals={margin.totals} />
          <Figures figured={margin.totals} includesRunning={margin.campaigns.some(campaignRuns)} />
        </div>
      </section>
      {margin.campaigns.map((campaign) => <CampaignLevel key={campaign.campaign_id} campaign={campaign} {...costs} />)}
    </div>
  );
}
