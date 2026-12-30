import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { api } from "../api";
import { useAuth } from "../auth";
import { SINCE, useMonth } from "../month";
import { Empty, ErrorNote, Loading, Note, PageHeader, Panel, Section, Select, Table, Td } from "../components/ui";

export const typeName = (type: string) => (type === "Intensive" ? "Intensive online" : type);
const TYPES = ["Academy", "Intensive", "External", "Not recorded"] as const;
export type Type = (typeof TYPES)[number];
export const COLOR: Record<Type, string> = {
  Academy: "var(--type-academy)",
  Intensive: "var(--type-intensive)",
  External: "var(--type-external)",
  "Not recorded": "var(--faint)",
};

export type Job = { company: string; job: string; title: string; latest: string; months: string[]; role?: string; status: string; skills: string[] };
export type Funnel = {
  jobs: { id: string; date: string; name: string; openings: string; selects: string; status: string }[];
  problems: string[];
  notes: string[];
  stages: { label: string; total: number | null; split: Record<Type, number> | null }[];
  batches: { job: string; batch: number; stages: Funnel["stages"] }[];
  selects: { name: string; mobile: string; type: Type }[];
  rounds: { name: string; profiles: number; rounds: { name: string; counts: Record<string, number> }[] }[];
  tabs: { name: string; profiles: number; counted: number; shared: Funnel["stages"][number]; selects: Funnel["stages"][number] }[];
  mapped: string[] | null;
};

/** Openings per job, counting a job listed on two work log rows once. */
export function openings(jobs: Funnel["jobs"]) {
  const perJob = new Map<string, number>();
  for (const j of jobs) {
    const value = Number.parseInt(j.openings, 10); // a later row may leave the cell blank
    const key = j.id || j.name;
    if (Number.isFinite(value)) perJob.set(key, Math.max(value, perJob.get(key) ?? 0));
  }
  const known = [...perJob.values()];
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
}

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

export function SkillTags({ skills }: { skills: string[] }) {
  if (!skills.length) return <div className="text-xs text-faint">Skills not listed</div>;
  return (
    <div className="mt-1 flex flex-wrap gap-1">
      {skills.map((s) => <span key={s} className="whitespace-nowrap rounded bg-sunken px-1.5 py-0.5 text-xs font-normal text-muted">{s}</span>)}
    </div>
  );
}

type Match = { skills: string[]; total: number; items: { mobile: string; name: string; type: Type; matched: string[]; shortlisted: number; jobs: string[] }[] };

/** Students shortlisted for similar jobs who could be put forward for this one. */
function Consider({ job }: { job: string }) {
  const [product, setProduct] = useState("");
  const q = useQuery({
    queryKey: ["match", job, product],
    queryFn: () => api<Match>(`/api/v1/funnel/match?since=${SINCE}&job=${encodeURIComponent(job)}&product=${encodeURIComponent(product)}`),
    retry: false,
  });
  return (
    <Section title="Students to consider" aside={q.data ? `${n(q.data.total)} found` : ""}>
      <p className="mb-2 text-xs text-muted">
        Shortlisted for jobs from 19 Nov that need the same skills, never selected, and not already applied to this job.
        Skills are taken from those jobs, not from resumes, so check each profile first.
      </p>
      <Select className="mb-3 max-w-60" aria-label="Product of suggested students" value={product} onChange={(e) => setProduct(e.target.value)}>
        <option value="">All products</option>
        {TYPES.map((t) => <option key={t} value={t}>{typeName(t)}</option>)}
      </Select>
      {q.isLoading ? <Loading label="Looking…" /> : q.error ? <ErrorNote error={q.error} /> : !q.data?.items.length ? (
        <Empty title={q.data && !q.data.skills.length ? "This job has no skills listed in the work log" : "No matching student"} />
      ) : (
        <>
          <Table head={["Name", "Mobile", "Product", "Matching skills", "Shortlisted for"]}>
            {q.data.items.map((p) => (
              <tr key={p.mobile}>
                <Td className="align-top">{p.name || "–"}</Td>
                <Td className="num align-top">{p.mobile}</Td>
                <Td className="align-top"><span className="flex items-center gap-1.5 whitespace-nowrap"><Swatch type={p.type} />{typeName(p.type)}</span></Td>
                <Td className="align-top">
                  <div className="num text-xs text-muted">{p.matched.length} of {q.data!.skills.length}</div>
                  <SkillTags skills={p.matched} />
                </Td>
                <Td className="align-top"><div className="max-h-20 overflow-y-auto">{p.jobs.map((title, i) => <div key={i}>{title}</div>)}</div></Td>
              </tr>
            ))}
          </Table>
          {q.data.total > q.data.items.length && <p className="mt-2 text-xs text-muted">Showing the closest {q.data.items.length}.</p>}
        </>
      )}
    </Section>
  );
}

/** Each company sheet tab on its own, with a tick box for what counts towards this job. */
function Tabs({ job, data }: { job: string; data: Funnel }) {
  const client = useQueryClient();
  const { can } = useAuth();
  const chosen = data.mapped ?? data.tabs.filter((t) => t.counted).map((t) => t.name);
  const save = useMutation({
    mutationFn: (tabs: string[]) => api("/api/v1/funnel/tabs", { method: "PUT", body: { job, tabs } }),
    onSuccess: () => client.invalidateQueries(),
  });
  const split = (stage: Funnel["stages"][number]) => TYPES.filter((t) => stage.split?.[t]).map((t) => (
    <div key={t} className="flex items-center gap-1.5 whitespace-nowrap text-xs text-muted"><Swatch type={t} />{typeName(t)} {n(stage.split![t])}</div>
  ));
  return (
    <Section title="Company sheet tabs" aside={can("editor") ? "Tick the tabs that belong to this job" : "Only an editor can change these"}>
      {save.error && <ErrorNote error={save.error} />}
      <Table head={["Count", "Tab", "Shared with company", "Final selects"]}>
        {data.tabs.map((t, i) => {
          const on = chosen.includes(t.name);
          return (
            <tr key={i} className={t.counted ? "" : "text-faint"}>
              <Td className="align-top">
                <input type="checkbox" aria-label={`Count ${t.name}`} checked={on} disabled={!can("editor") || save.isPending || (on && chosen.length === 1)}
                  onChange={() => save.mutate(on ? chosen.filter((x) => x !== t.name) : [...chosen, t.name])} />
              </Td>
              <Td className="align-top font-medium">
                {t.name.trim()}
                {t.counted > 0 && t.counted < t.profiles && <div className="text-xs font-normal text-muted">{n(t.counted)} of {n(t.profiles)} counted</div>}
              </Td>
              <Td className="num align-top"><div className="font-semibold">{n(t.shared.total ?? 0)}</div>{split(t.shared)}</Td>
              <Td className="num align-top"><div className="font-semibold">{n(t.selects.total ?? 0)}</div>{split(t.selects)}</Td>
            </tr>
          );
        })}
      </Table>
      {data.mapped && can("editor") && (
        <button type="button" className="mt-2 text-sm text-primary hover:underline" disabled={save.isPending} onClick={() => save.mutate([])}>
          Reset to the usual rules
        </button>
      )}
    </Section>
  );
}

export function CompanyFunnelPage() {
  const [params, setParams] = useSearchParams();
  const { month, setMonth, setValues, extra } = useMonth();
  const list = useQuery({ queryKey: ["funnel-jobs", "every", extra], queryFn: () => api<Job[]>(`/api/v1/funnel?${extra.slice(1)}`), staleTime: 60_000, retry: false });
  const inMonth = (list.data ?? []).filter((j) => !month || j.months?.includes(month));
  const wanted = params.get("job");
  // A link can point at a job the filters leave out. Show that job and say so, not another one.
  const every = useQuery({ queryKey: ["funnel-jobs", "every", ""], queryFn: () => api<Job[]>("/api/v1/funnel?"), staleTime: 60_000, retry: false, enabled: !!wanted });
  const listed = inMonth.find((j) => j.job === wanted);
  const outside = listed ? undefined : every.data?.find((j) => j.job === wanted);
  const looking = !!wanted && !listed && every.isLoading;
  const picked = looking ? undefined : listed ?? outside ?? inMonth[0];
  // Changing a filter here moves on to the jobs it leaves.
  const filters = `${month}|${extra}`;
  const before = useRef(filters);
  useEffect(() => {
    if (before.current !== filters) setParams({}, { replace: true });
    before.current = filters;
  }, [filters, setParams]);
  const url = picked ? `/api/v1/funnel/company?name=${encodeURIComponent(picked.company)}&job=${encodeURIComponent(picked.job)}` : "";
  const key = ["funnel", picked?.company, picked?.job];
  const q = useQuery({ queryKey: key, queryFn: () => api<Funnel>(url), enabled: !!picked, staleTime: 600_000, retry: false });

  return (
    <>
      <PageHeader
        title="Job funnel"
        sub="From applications to final selects, for one Job ID, read from its internal sheets and company sheet."
      />
      {list.isLoading || looking ? <Loading label="Opening the work log…" /> : list.error ? <ErrorNote error={list.error} /> : (
        <>
          <Select className="mb-5 max-w-xl" aria-label="Job" value={picked?.job ?? ""} onChange={(e) => setParams({ job: e.target.value })}>
            {[...(outside ? [outside] : []), ...inMonth].map((j) => <option key={`${j.company} ${j.job}`} value={j.job}>{j.title}{j.latest && ` · ${j.latest}`} · Job {j.job.slice(0, 8)} · {j.status}</option>)}
          </Select>
          {outside && (
            <div className="-mt-2 mb-5">
              <Note>
                This job does not match the month or filters at the top.{" "}
                <button type="button" className="text-primary hover:underline" onClick={() => { before.current = "|"; setMonth(""); setValues({ company: "", status: "", pc: "", crm: "", skill: "" }); }}>Clear them</button>
              </Note>
            </div>
          )}
          {picked && <div className="-mt-3 mb-5"><SkillTags skills={picked.skills} /></div>}
          {!picked && !list.isLoading && <Empty title="No job matches these filters" />}
          {q.isLoading ? <Loading label="Loading this job…" /> : q.error ? <ErrorNote error={q.error} /> : q.data && (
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

              {q.data.tabs.length > 1 && <Tabs job={picked!.job} data={q.data} />}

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

              <Consider key={picked!.job} job={picked!.job} />

              <Section title="Jobs in the work log">
                <Table head={["Date", "Job", "Company status", "Openings", "Selects (work log)"]}>
                  {q.data.jobs.map((j, i) => (
                    <tr key={i}>
                      <Td>{j.date}</Td>
                      <Td>{j.name}</Td>
                      <Td>{j.status}</Td>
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
