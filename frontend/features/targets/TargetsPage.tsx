"use client";

import { useId, useState } from "react";

import { namesAreMasked } from "@/features/linking/AdformName";
import { browserApiClient } from "@/lib/api/browser-client";
import {
  getDefaults,
  recordDefaultTargetMargin,
  recordDefaultThreshold,
  type DefaultsResponse,
} from "@/lib/api/targets";
import { useApiCall } from "@/lib/api/useApiCall";
import { useReportForbidden } from "@/lib/auth/ForbiddenPages";
import { useHasAnyRole } from "@/lib/auth/RolesContext";
import { AccessDeniedPage } from "@/lib/components/AccessDeniedPage";
import { SessionExpiredPage } from "@/lib/components/SessionExpiredPage";
import { CampaignTargetsDialog } from "./CampaignTargetsDialog";
import { FAMILY_LABEL, KIND_LABEL, METRIC_LABEL, PAGE_TITLE } from "./messages";
import { SettingBlock } from "./SettingBlock";

interface CampaignOption {
  id: number;
  name: string;
}

/** What GET /campaigns returns of a campaign, started or not. */
interface CampaignListItem {
  id: number;
  name: string;
}

/** Every campaign, whether or not any of its flights has started, so that its values are set before its launch. */
function CampaignSelector({ canEdit, onBlocked }: { canEdit: boolean; onBlocked: (kind: "unauthenticated" | "forbidden") => void }) {
  const selectId = useId();
  const [chosen, setChosen] = useState("");
  const [open, setOpen] = useState<number | null>(null);
  const { state } = useApiCall("campaigns#targets", (client) => client.get<CampaignListItem[]>("/campaigns"));
  const masked = namesAreMasked();
  const options: CampaignOption[] = state.status === "ready" ? state.data.map(({ id, name }) => ({ id, name })) : [];

  return (
    <section aria-label="Objetivos y avisos de una campaña">
      <h2>Objetivos y avisos de una campaña</h2>
      <div className="form-field">
        <label htmlFor={selectId}>Campaña</label>
        <select id={selectId} value={chosen} onChange={(event) => setChosen(event.target.value)}>
          <option value="">Elige una campaña</option>
          {options.map((option) => (
            <option key={option.id} value={String(option.id)}>{masked ? `Campaña ${option.id}` : option.name}</option>
          ))}
        </select>
        <button type="button" disabled={chosen === ""} onClick={() => setOpen(options.find((option) => String(option.id) === chosen)?.id ?? null)}>Abrir objetivos y avisos</button>
      </div>
      {(state.status === "error") && (
        <p role="alert" className="notice notice-error">No se pudo cargar la lista de campañas. Inténtalo de nuevo más tarde.</p>
      )}
      {open !== null && (
        <CampaignTargetsDialog campaignId={open} canEdit={canEdit} onClose={() => setOpen(null)} onBlocked={onBlocked} />
      )}
    </section>
  );
}

function Defaults({ defaults, canEdit, onSaved, onBlocked }: {
  defaults: DefaultsResponse;
  canEdit: boolean;
  onSaved: () => void;
  onBlocked: (kind: "unauthenticated" | "forbidden") => void;
}) {
  const record = async (write: () => Promise<unknown>) => {
    await write();
    onSaved();
  };
  return (
    <>
      {defaults.target_margins.map((entry) => (
        <SettingBlock
          key={entry.channel_family} title={`Margen objetivo por defecto · ${FAMILY_LABEL[entry.channel_family]}`}
          inForce={entry.in_force} history={entry.history} canEdit={canEdit} allowInherit={false} onBlocked={onBlocked}
          onSave={(value) => record(() => recordDefaultTargetMargin(browserApiClient(), entry.channel_family, value ?? ""))}
        />
      ))}
      {defaults.thresholds.map((entry) => (
        <SettingBlock
          key={`${entry.format_kind}-${entry.metric}`}
          title={`Umbral por defecto · ${KIND_LABEL[entry.format_kind]} · ${METRIC_LABEL[entry.metric]}`}
          inForce={entry.in_force} history={entry.history} canEdit={canEdit} allowInherit={false} onBlocked={onBlocked}
          onSave={(value) => record(() => recordDefaultThreshold(browserApiClient(), entry.format_kind, entry.metric, value ?? ""))}
        />
      ))}
    </>
  );
}

/** «Objetivos y umbrales»: the default target margins and quality thresholds with their history by name, the forms
 * of operations and the campaign selector. The server validates and resolves every value: nothing is computed here. */
export function TargetsPage() {
  const [reloads, setReloads] = useState(0);
  const [blocked, setBlocked] = useState<"forbidden" | "unauthenticated" | null>(null);
  const canEdit = useHasAnyRole("operations");
  const { state } = useApiCall(`targets-defaults#${reloads}`, getDefaults);
  // The last defaults read stay on screen while they are read again, so that what is typed in the other forms is kept.
  const [lastRead, setLastRead] = useState<DefaultsResponse | null>(null);
  if (state.status === "ready" && lastRead !== state.data) setLastRead(state.data);
  const shown = state.status === "ready" ? state.data : lastRead;
  const forbidden = state.status === "forbidden" || blocked === "forbidden";
  useReportForbidden("/targets", forbidden);

  if (state.status === "unauthenticated" || blocked === "unauthenticated") return <SessionExpiredPage />;
  if (forbidden) return <AccessDeniedPage message="No tienes permiso para ver los objetivos y umbrales." />;

  return (
    <div>
      <h1>{PAGE_TITLE}</h1>
      {state.status === "loading" && shown === null && <div role="status" className="notice notice-info">Cargando objetivos y umbrales…</div>}
      {state.status === "error" && (
        <div role="alert" className="notice notice-error">No se pudieron cargar los objetivos y umbrales. Inténtalo de nuevo más tarde.</div>
      )}
      {shown !== null && (
        <Defaults defaults={shown} canEdit={canEdit} onSaved={() => setReloads((count) => count + 1)} onBlocked={setBlocked} />
      )}
      <CampaignSelector canEdit={canEdit} onBlocked={setBlocked} />
    </div>
  );
}
