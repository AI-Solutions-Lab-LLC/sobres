import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api, type ApiFailure, type ResultPayload } from "@/api/client";
import { ResultTable } from "@/components/ResultTable";
import { Card, CardTitle } from "@/components/ui/card";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs";

/** Shown on every panel, before any number: the same words the CLI prints first. */
export const RESEARCH_LABEL =
  "research only: not investment advice; paper sleeve, sizes no real money, nothing here places an order";

type Params = Record<string, unknown>;

interface Panel {
  id: string;
  title: string;
  route: string;
  command: string;
  params: Params;
  empty: string;
}

// Each panel is one registry command, called through the route the registry generates.
const PANELS: Panel[] = [
  {
    id: "candidates",
    title: "candidates",
    route: "/api/v1/options/scan",
    command: "sobres options scan",
    params: {},
    empty: "no candidates: no earnings event inside the scan horizon passed the gates",
  },
  {
    id: "models",
    title: "models",
    route: "/api/v1/options/models",
    command: "sobres options models",
    params: {},
    empty: "no strategy or score version saved yet; run options backtest or options score",
  },
  {
    id: "recommendations",
    title: "recommendations",
    route: "/api/v1/options/recommendations",
    command: "sobres options recommendations --history",
    params: { history: true },
    empty: "no recommendations stored; options scan lists research candidates without publishing",
  },
  {
    id: "positions",
    title: "paper positions",
    route: "/api/v1/options/position/list",
    command: "sobres options position list",
    params: {},
    empty: "no paper positions marked; you add one by hand with options position record",
  },
];

function parameterLine(p: Record<string, unknown> | undefined): string {
  if (!p) return "";
  return Object.entries(p)
    .map(([k, v]) => `${k.replace(/_/g, " ")} ${String(v)}`)
    .join(", ");
}

function count(rows: Record<string, unknown>[], column: string, value: string): number {
  return rows.filter((r) => r[column] === value).length;
}

/** The stale, revised, overdue and empty states each get a sentence, never a silent row. */
function StateBanners({ id, result, rows }: { id: string; result: ResultPayload; rows: Record<string, unknown>[] }) {
  const lines: string[] = [];
  if (id === "recommendations") {
    const stale = count(rows, "state", "expired") + count(rows, "state", "invalidated");
    const revised = count(rows, "status", "revised");
    if (stale) lines.push(`${stale} revision(s) are stale (expired or invalidated) and are not actionable.`);
    if (revised) lines.push(`${revised} revision(s) were revised; the history keeps every one.`);
    if (result.calibrated !== true) lines.push("The score has no held-out calibration table: nothing here is actionable.");
  }
  if (id === "candidates" && result.calibrated !== true) {
    lines.push("Uncalibrated threshold: rows above it are candidates for research, not actionable.");
  }
  if (id === "positions") {
    const overdue = Number(result.overdue ?? 0);
    if (overdue) {
      lines.push(
        `${overdue} position(s) are past the exit deadline and not marked closed. They stay open and keep using capacity until you record the close. This does not say the account is flat.`,
      );
    }
    lines.push("These are entries you marked by hand. They are not a broker account and no order was sent.");
  }
  if (lines.length === 0) return null;
  return (
    <ul className="mb-2 space-y-0.5 text-sm" role="status">
      {lines.map((l) => (
        <li key={l} className="text-warn">
          {l}
        </li>
      ))}
    </ul>
  );
}

function PanelBody({ panel }: { panel: Panel }) {
  const { data, error, isLoading } = useQuery({
    queryKey: ["options", panel.id],
    queryFn: () => api.post<ResultPayload>(panel.route, panel.params),
  });
  if (isLoading) return <p className="text-sm text-fg-muted">loading…</p>;
  if (error || !data) {
    const failure = error as ApiFailure | null;
    return <p className="text-sm text-fail">{failure?.body?.error ?? "could not load this view"}</p>;
  }
  const rows = data.rows ?? [];
  const columns = data.columns ?? (rows[0] ? Object.keys(rows[0]) : []);
  const notes = (data.notes as string[] | undefined) ?? [];
  return (
    <div>
      <p className="mb-1 text-xs font-semibold uppercase" data-testid="research-label">
        {String(data.label ?? "research")}: {RESEARCH_LABEL}
      </p>
      <p className="mb-2 text-xs text-fg-muted">parameters: {parameterLine(data.parameters as Record<string, unknown>)}</p>
      <StateBanners id={panel.id} result={data} rows={rows} />
      {rows.length === 0 ? <p className="text-sm">{panel.empty}</p> : <ResultTable columns={columns} rows={rows} name={`options-${panel.id}`} />}
      <ul className="mt-2 space-y-0.5 text-xs text-fg-muted">
        {notes.map((n) => (
          <li key={n}>{n}</li>
        ))}
      </ul>
      <p className="mt-2 text-xs text-fg-muted">
        equivalent command: <code>{panel.command}</code>
      </p>
    </div>
  );
}

/** Read-only research views over the options commands; owner actions stay in the terminal. */
export function OptionsView() {
  return (
    <Card>
      <CardTitle>options: pre-earnings research</CardTitle>
      <Tabs defaultValue="candidates">
        <TabsList>
          {PANELS.map((p) => (
            <TabsTrigger key={p.id} value={p.id}>
              {p.title}
            </TabsTrigger>
          ))}
        </TabsList>
        {PANELS.map((p) => (
          <TabsContent key={p.id} value={p.id}>
            <PanelBody panel={p} />
          </TabsContent>
        ))}
      </Tabs>
      <div className="mt-4 space-y-1 border-t border-border pt-3 text-sm">
        <p>
          Mark a paper position you entered yourself: <Link className="text-accent underline" to="/commands/options.position.record">options position record</Link>. Record its close:{" "}
          <Link className="text-accent underline" to="/commands/options.position.close">options position close</Link>.
        </p>
        <p className="text-fg-muted">
          Promoting a model version and setting the score threshold change what the tool recommends, so they run only from a terminal: <code>sobres options promote</code> and{" "}
          <code>sobres options threshold set</code>. This page has no form for either.
        </p>
      </div>
    </Card>
  );
}
