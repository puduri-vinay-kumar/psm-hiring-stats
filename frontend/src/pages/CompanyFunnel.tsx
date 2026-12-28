import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { Button, Empty, ErrorNote, Loading, Note, PageHeader, Panel, Section, Select, Table, Td } from "../components/ui";

export const typeName = (type: string) => (type === "Intensive" ? "Intensive online" : type);
const TYPES = ["Academy", "Intensive", "External", "Not recorded"] as const;
export type Type = (typeof TYPES)[number];
export const COLOR: Record<Type, string> = {
  Academy: "var(--type-academy)",
  Intensive: "var(--type-intensive)",
  External: "var(--type-external)",
  "Not recorded": "var(--faint)",
};

export type Job = { company: string; job: string; title: string; latest: string };
export type Funnel = {
  jobs: { id: string; date: string; name: string; openings: string; selects: string }[];
  problems: string[];
  notes: string[];
  stages: { label: string; total: number | null; split: Record<Type, number> | null }[];
  batches: { job: string; batch: number; stages: Funnel["stages"] }[];
  selects: { name: string; mobile: string; type: Type }[];
  rounds: { name: string; profiles: number; rounds: { name: string; counts: Record<string, number> }[] }[];
};

const n = (value: number) => value.toLocaleString("en-IN");

export function Swatch({ type }: { type: Type }) {
  return <span aria-hidden className="inline-block h-2.5 w-2.5 shrink-0 rounded-sm" style={{ background: COLOR[type] }} />;
}

/** One funnel step: how many, and the mix of student types. */
function Stage({ stage }: { stage: Funnel["stages"][number] }) {
  const { total, split } = stage;
  return (
    <div className="grid gap-2 border-b border-line p-4 last:border-0 sm:grid-cols-[200px_1fr] sm:gap-6">
      <div>
        <div className="text-sm text-muted">{stage.label}</div>
        <div className="num text-3xl font-semibold text-ink">{total === null ? "–" : n(total)}</div>
      </div>
      {total === null || !split ? (
        <div className="self-center text-sm text-muted">No sheet to read this from.</div>
      ) : (
        <div className="self-center">
          <div className="flex h-4 gap-0.5 overflow-hidden rounded" aria-hidden>
            {total === 0 ? <div className="w-full bg-sunken" /> : TYPES.filter((t) => split[t]).map((t) => (
              <div key={t} title={`${typeName(t)}: ${n(split[t])}`} style={{ flexGrow: split[t], flexBasis: 0, minWidth: 4, background: COLOR[t] }} />
            ))}
          </div>
          <ul className="mt-2 flex flex-wrap gap-x-5 gap-y-1 text-sm">
            {TYPES.map((t) => (
              <li key={t} className="flex items-center gap-1.5">
                <Swatch type={t} />
                <span className="text-muted">{typeName(t)}</span>
                <span className="num font-semibold text-ink">{n(split[t])}</span>
                {total > 0 && split[t] > 0 && <span className="num text-xs text-muted">{Math.round((100 * split[t]) / total)}%</span>}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

export function CompanyFunnelPage() {
  const [params, setParams] = useSearchParams();
  const client = useQueryClient();
  const [refreshing, setRefreshing] = useState(false);
  const list = useQuery({ queryKey: ["funnel-jobs"], queryFn: () => api<Job[]>("/api/v1/funnel"), staleTime: 60_000, retry: false });
  const wanted = params.get("job");
  const picked = list.data?.find((j) => j.job === wanted) ?? list.data?.[0];
  const url = picked ? `/api/v1/funnel/company?name=${encodeURIComponent(picked.company)}&job=${encodeURIComponent(picked.job)}` : "";
  const key = ["funnel", picked?.company, picked?.job];
  const q = useQuery({ queryKey: key, queryFn: () => api<Funnel>(url), enabled: !!picked, staleTime: 600_000, retry: false });

  async function refresh() {
    setRefreshing(true);
    try {
      client.setQueryData(key, await api<Funnel>(`${url}&refresh=true`));
    } finally {
      setRefreshing(false);
    }
  }

  return (
    <>
      <PageHeader
        title="Job funnel"
        sub="From applications to final selects, for one Job ID, read from its internal sheets and company sheet."
        actions={<Button onClick={refresh} disabled={!q.data || refreshing}>{refreshing ? "Refreshing…" : "Refresh"}</Button>}
      />
      {list.isLoading ? <Loading label="Opening the work log…" /> : list.error ? <ErrorNote error={list.error} /> : (
        <>
          <Select className="mb-5 max-w-xl" aria-label="Job" value={picked?.job ?? ""} onChange={(e) => setParams({ job: e.target.value })}>
            {list.data!.map((j) => <option key={`${j.company} ${j.job}`} value={j.job}>{j.title}{j.latest && ` · ${j.latest}`} · Job {j.job.slice(0, 8)}</option>)}
          </Select>
          {q.isLoading ? <Loading label="Reading this job's sheets…" /> : q.error ? <ErrorNote error={q.error} /> : q.data && (
            <>
              {q.data.problems.length > 0 && (
                <div className="mb-5">
                  <Note tone="warn">
                    <div className="font-medium">Some data is missing, so counts may be low.</div>
                    <ul className="list-disc pl-5">{q.data.problems.map((p) => <li key={p}>{p}</li>)}</ul>
                  </Note>
                </div>
              )}
              {q.data.notes.map((note) => <div key={note} className="mb-5"><Note>{note}</Note></div>)}
              <Panel className="mb-2">{q.data.stages.map((s) => <Stage key={s.label} stage={s} />)}</Panel>
              <p className="mb-8 text-xs text-muted">
                Each person is counted once per step, for this Job ID only. The company sheet can include earlier batches, so a step can be larger than the one above.
                Intensive Offline students are left out. "Not recorded" means the sheets don't say the student's type.
              </p>

              {q.data.batches.length > 0 && (
                <Section title="Batches">
                  <Table head={["Job", "Batch", "Applied (TA)", "Resume shortlisted (RS)", "Profiles shared (SP)"]}>
                    {q.data.batches.map((b, i) => (
                      <tr key={i}>
                        <Td className="align-top">{b.job}</Td>
                        <Td className="num align-top">{b.batch}</Td>
                        {b.stages.map((s) => (
                          <Td key={s.label} className="num align-top">
                            {s.total === null || !s.split ? <span className="text-faint">–</span> : (
                              <>
                                <div className="font-semibold">{n(s.total)}</div>
                                {TYPES.filter((t) => s.split![t]).map((t) => (
                                  <div key={t} className="flex items-center gap-1.5 whitespace-nowrap text-xs text-muted">
                                    <Swatch type={t} />{typeName(t)} {n(s.split![t])}
                                  </div>
                                ))}
                              </>
                            )}
                          </Td>
                        ))}
                      </tr>
                    ))}
                  </Table>
                  <p className="mt-2 text-xs text-muted">A tab with no number is batch 1. "–" means the sheet has no such tab. A person in two batches appears in both rows but counts once in the totals above.</p>
                </Section>
              )}

              <Section title="Final selects" aside={`${q.data.selects.length} people`}>
                {!q.data.selects.length ? <Empty title="No final selects marked in the company sheet yet" /> : (
                  <Table head={["Name", "Mobile", "Student type"]}>
                    {q.data.selects.map((p) => (
                      <tr key={p.mobile}>
                        <Td>{p.name || "–"}</Td>
                        <Td className="num">{p.mobile}</Td>
                        <Td><span className="flex items-center gap-1.5"><Swatch type={p.type} />{typeName(p.type)}</span></Td>
                      </tr>
                    ))}
                  </Table>
                )}
              </Section>

              {q.data.rounds.length > 0 && (
                <Section title="Interview rounds">
                  <Table head={["Role or batch", "Profiles", "Results by round"]}>
                    {q.data.rounds.map((tab, i) => (
                      <tr key={i}>
                        <Td className="align-top">{tab.name}</Td>
                        <Td className="num align-top">{n(tab.profiles)}</Td>
                        <Td>
                          {!tab.rounds.length ? <span className="text-muted">Not updated</span> : tab.rounds.map((r, j) => (
                            <div key={j}><span className="font-medium">{r.name}:</span> {Object.entries(r.counts).map(([status, count]) => `${status} ${count}`).join(" · ")}</div>
                          ))}
                        </Td>
                      </tr>
                    ))}
                  </Table>
                </Section>
              )}

              <Section title="Jobs in the work log">
                <Table head={["Date", "Job", "Openings", "Selects (work log)"]}>
                  {q.data.jobs.map((j, i) => (
                    <tr key={i}>
                      <Td>{j.date}</Td>
                      <Td>{j.name}</Td>
                      <Td>{j.openings || "–"}</Td>
                      <Td>{j.selects || "–"}</Td>
                    </tr>
                  ))}
                </Table>
              </Section>
            </>
          )}
        </>
      )}
    </>
  );
}
