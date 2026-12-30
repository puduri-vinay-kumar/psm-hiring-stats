import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { Link } from "react-router-dom";
import { api, download, qs } from "../api";
import { Button, Empty, ErrorNote, Figure, Loading, PageHeader, Section, Select, Table, Td } from "../components/ui";
import { SINCE, useMonth } from "../month";
import { Swatch, typeName, type Type } from "./CompanyFunnel";

type Data = {
  jobs: number;
  with_results: number;
  products: { name: Type; stages: number[] }[];
  statuses: { name: string; jobs: number; openings: number; selects: number }[];
  attention: { job: string; title: string; status: string; days: number | null; openings: number | null; shortlisted: number | null; shared: number | null; selects: number; issues: string[] }[];
  rounds: { name: string; cleared: number; rejected: number; no_show: number; waiting: number }[];
  skills: { name: string; includes: string[]; jobs: number; openings: number; recent: number; open: number; ready: Record<Type, number>; products: Record<Type, number[]> }[];
  recent_days: number;
  team: Record<"pc" | "crm", { name: string; jobs: number; openings: number; selects: number; follow_up: number }[]>;
  weeks: { week: string; jobs: number; openings: number; applied: number; shortlisted: number }[];
  prospects: { mobile: string; name: string; type: Type; applied: number; shortlisted: number; cleared: number; last: string; skills: string[] }[];
  repeat_shortlisted: Record<Type, number>;
};

const n = (value: number) => value.toLocaleString("en-IN");
const percent = (part: number, whole: number) => (whole ? `${((100 * part) / whole).toFixed(part && (100 * part) / whole < 10 ? 1 : 0)}%` : "–");

/** A count with its share of the step before. */
function Step({ value, before }: { value: number; before: number }) {
  return (
    <Td num>
      <div className="font-semibold">{n(value)}</div>
      <div className="text-xs text-muted">{percent(value, before)}</div>
    </Td>
  );
}

/** What each skill's jobs led to, for everyone or one product. */
function Skills({ skills, days }: { skills: Data["skills"]; days: number }) {
  const [product, setProduct] = useState<Type | "">("");
  const widest = Math.max(1, ...skills.map((s) => s.jobs));
  const counts = (s: Data["skills"][number]) =>
    product ? s.products[product] : [0, 1, 2, 3].map((i) => Object.values(s.products).reduce((a, p) => a + p[i], 0));
  return (
    <Section title="Tech stacks to focus on" aside="From each job's Tech Stack">
      <Select className="mb-3 max-w-60" aria-label="Product for skills" value={product} onChange={(e) => setProduct(e.target.value as Type | "")}>
        <option value="">All products</option>
        {(["Academy", "Intensive", "External", "Not recorded"] as Type[]).map((t) => <option key={t} value={t}>{typeName(t)}</option>)}
      </Select>
      <Table head={["Skill", "Jobs", `New in ${days} days`, "Openings still open", "Ready students", "What it suggests", "Applied", "Shortlisted", "Selects"]}>
        {skills.map((s) => {
          const [applied, shortlisted, , selects] = counts(s);
          const ready = product ? s.ready[product] : Object.values(s.ready).reduce((a, b) => a + b, 0);
          const hint = !s.open ? "No open openings" : ready < s.open ? "Short of ready students" : "Ready students available";
          return (
            <tr key={s.name}>
              <Td>
                {s.name}
                {(s.includes.length > 1 || s.includes[0] !== s.name) && <div className="text-xs text-muted">{s.includes.join(", ")}</div>}
                <div aria-hidden className="mt-1 h-1.5 rounded bg-primary" style={{ width: `${(100 * s.jobs) / widest}%` }} />
              </Td>
              <Td num>{s.jobs}</Td>
              <Td num>{s.recent}</Td>
              <Td num>{n(s.open)}</Td>
              <Td num>{n(ready)}</Td>
              <Td className={ready < s.open ? "font-semibold text-bad" : "text-muted"}>{hint}</Td>
              <Td num>{n(applied)}</Td>
              <Step value={shortlisted} before={applied} />
              <Td num>{n(selects)}</Td>
            </tr>
          );
        })}
      </Table>
      <p className="mt-2 text-xs text-muted">
        Ready students were shortlisted for a job with this skill and are not selected anywhere yet. Openings still open leave out jobs marked Hiring Done or Not Hired.
        A job with several skills counts under each of them, so the rows add up to more than the totals.
      </p>
    </Section>
  );
}

type Prospect = {
  mobile: string; name: string; type: Type; applied: number; shortlisted: number; shared: number; cleared: number; rejected: number; last: string;
  jobs: { job: string; title: string; stage: string; result: string; round: string; skills: string[] }[];
};
const STEP = 25;
const day = (iso: string) => (iso ? new Date(`${iso}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "–");

/** Shortlisted before and not selected yet, best track record first. Follows the filters at the top. */
function Prospects() {
  const { month, values } = useMonth();
  const [product, setProduct] = useState<Type | "">("");
  const [stage, setStage] = useState("prospects");
  const [shown, setShown] = useState(STEP);
  const filters = { since: SINCE, month, ...values, channel: product, show: stage, sort: "prospects", unplaced: true };
  const query = qs({ ...filters, limit: shown });
  const q = useQuery({
    queryKey: ["prospects", query],
    queryFn: () => api<{ total: number; items: Prospect[] }>(`/api/v1/funnel/students${query}`),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const save = useMutation({ mutationFn: () => download("/api/v1/funnel/students.csv", filters, "strongest-students.csv") });
  const pick = <T extends string>(set: (v: T) => void) => (e: { target: { value: string } }) => {
    set(e.target.value as T);
    setShown(STEP);
  };
  return (
    <Section title="Strongest students not placed yet" aside={q.data ? `${n(q.data.total)} students` : ""}>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Select className="max-w-60" aria-label="Product of strongest students" value={product} onChange={pick<Type | "">(setProduct)}>
          <option value="">All products</option>
          {(["Academy", "Intensive", "External", "Not recorded"] as Type[]).map((t) => <option key={t} value={t}>{typeName(t)}</option>)}
        </Select>
        <Select className="max-w-72" aria-label="Which students" value={stage} onChange={pick(setStage)}>
          <option value="prospects">Shortlisted before, not selected</option>
          <option value="in_process">In interview rounds now</option>
          <option value="rejected">Reached a round, then rejected</option>
          <option value="never_selected">Shortlisted 2+ times, not selected</option>
          <option value="not_shared">Shortlisted, never shared with a company</option>
        </Select>
        <Button className="ml-auto" onClick={() => save.mutate()} disabled={save.isPending || !q.data?.total}>Download list</Button>
      </div>
      {save.error && <ErrorNote error={save.error} />}
      {q.isLoading ? <Loading /> : q.error ? <ErrorNote error={q.error} /> : !q.data?.items.length ? <Empty title="No student matches" /> : (
        <>
          <Table head={["#", "Name", "Mobile", "Product", "Rounds cleared", "Shortlisted", "Shared", "Applied", "Newest job", "Shortlisted for"]}>
            {q.data.items.map((p, i) => {
              const good = p.jobs.filter((j) => j.stage !== "Applied");
              const skills = [...new Set(good.flatMap((j) => j.skills))];
              return (
                <tr key={p.mobile}>
                  <Td num className="align-top text-muted">{i + 1}</Td>
                  <Td className="align-top">{p.name || "–"}</Td>
                  <Td className="num align-top">{p.mobile}</Td>
                  <Td className="align-top"><span className="flex items-center gap-1.5 whitespace-nowrap"><Swatch type={p.type} />{typeName(p.type)}</span></Td>
                  <Td num className="align-top">{p.cleared}</Td>
                  <Td num className="align-top">{p.shortlisted}</Td>
                  <Td num className="align-top">{p.shared}</Td>
                  <Td num className="align-top">{p.applied}</Td>
                  <Td className="whitespace-nowrap align-top">{day(p.last)}</Td>
                  <Td className="align-top">
                    <div className="max-h-20 overflow-y-auto">
                      {good.map((j) => (
                        <div key={j.job}>
                          <Link to={`/company-funnel?job=${encodeURIComponent(j.job)}`} className="text-primary hover:underline">{j.title}</Link>
                          {j.result && <span className="text-muted"> · {j.result === "No Show" ? "No show" : j.result}{j.round ? ` in ${j.round}` : ""}</span>}
                        </div>
                      ))}
                      {skills.length > 0 && <div className="text-xs text-faint">{skills.join(", ")}</div>}
                    </div>
                  </Td>
                </tr>
              );
            })}
          </Table>
          <div className="mt-2 flex flex-wrap items-center gap-4 text-sm">
            <span className="text-muted">Showing {n(q.data.items.length)} of {n(q.data.total)}</span>
            {q.data.items.length < q.data.total && shown < 200 && (
              <button type="button" className="text-primary hover:underline" onClick={() => setShown(Math.min(200, shown + STEP))}>Show {STEP} more</button>
            )}
            <Link to={`/students?show=${stage}&sort=prospects&unplaced=1`} className="text-primary hover:underline">Open in Students for more filters</Link>
          </div>
          <p className="mt-2 text-xs text-muted">Ranked by interview rounds cleared, then number of shortlists, then share of applications shortlisted. The filters at the top of the page apply here too.</p>
        </>
      )}
    </Section>
  );
}

export function InsightsPage() {
  const { month, extra } = useMonth();
  const q = useQuery({ queryKey: ["insights", month, extra], queryFn: () => api<Data>(`/api/v1/funnel/insights?since=${SINCE}&month=${month}${extra}`), placeholderData: keepPreviousData, retry: false });
  const d = q.data;
  const openings = d?.statuses.reduce((a, s) => a + s.openings, 0) ?? 0;
  const selects = d?.statuses.reduce((a, s) => a + s.selects, 0) ?? 0;
  const repeat = d ? Object.values(d.repeat_shortlisted).reduce((a, b) => a + b, 0) : 0;

  return (
    <>
      <PageHeader title="Insights" sub="Jobs in the work log from 19 Nov 2026: where candidates drop off and what needs follow-up." />
      {q.isLoading ? <Loading label="Working it out…" /> : q.error ? <ErrorNote error={q.error} /> : !d || !d.jobs ? <Empty title="No job matches these filters" /> : (
        <>
          <div className="mb-8 grid gap-3 sm:grid-cols-4">
            <Figure label="Jobs" value={n(d.jobs)} />
            <Figure label="Openings" value={n(openings)} />
            <Figure label="Final selects" value={n(selects)} sub={`${percent(selects, openings)} of openings`} />
            <Figure label="Jobs needing follow-up" value={n(d.attention.length)} />
          </div>

          <Skills skills={d.skills} days={d.recent_days} />

          <Prospects />

          <Section title="Drop-off by product" aside="Each % is of the step before">
            <Table head={["Product", "Applied (TA)", "Resume shortlisted", "Shared with company", "Final selects"]}>
              {d.products.map((p) => (
                <tr key={p.name}>
                  <Td><span className="flex items-center gap-1.5"><Swatch type={p.name} />{typeName(p.name)}</span></Td>
                  <Td num><div className="font-semibold">{n(p.stages[0])}</div></Td>
                  <Step value={p.stages[1]} before={p.stages[0]} />
                  <Step value={p.stages[2]} before={p.stages[1]} />
                  <Step value={p.stages[3]} before={p.stages[2]} />
                </tr>
              ))}
            </Table>
            <p className="mt-2 text-xs text-muted">A person who applied to two jobs counts in both. Company sheets can include earlier batches.</p>
          </Section>

          <Section title="Needs follow-up" aside="Open jobs, oldest first">
            {!d.attention.length ? <Empty title="Nothing to follow up" /> : (
              <Table head={["Job", "Status", "Days", "Openings", "Shortlisted", "Shared", "Selects", "What to check"]}>
                {d.attention.map((a) => (
                  <tr key={`${a.title} ${a.job}`}>
                    <Td><Link to={`/company-funnel?job=${encodeURIComponent(a.job)}`} className="text-primary hover:underline">{a.title}</Link></Td>
                    <Td className="whitespace-nowrap">{a.status}</Td>
                    <Td num>{a.days ?? "–"}</Td>
                    <Td num>{a.openings ?? "–"}</Td>
                    <Td num>{a.shortlisted ?? "–"}</Td>
                    <Td num>{a.shared ?? "–"}</Td>
                    <Td num>{a.selects}</Td>
                    <Td>{a.issues.map((issue) => <div key={issue}>{issue}</div>)}</Td>
                  </tr>
                ))}
              </Table>
            )}
          </Section>

          <Section title="Interview rounds" aside={`Results filled in for ${d.with_results} of ${d.jobs} jobs`}>
            {!d.rounds.length ? <Empty title="No round results filled in yet" /> : (
              <Table head={["Round", "Cleared", "Rejected", "No show", "Waiting", "Cleared, of those decided", "No show, of those decided"]}>
                {d.rounds.map((r) => {
                  const decided = r.cleared + r.rejected + r.no_show;
                  return (
                    <tr key={r.name}>
                      <Td>{r.name}</Td>
                      <Td num>{n(r.cleared)}</Td>
                      <Td num>{n(r.rejected)}</Td>
                      <Td num>{n(r.no_show)}</Td>
                      <Td num>{n(r.waiting)}</Td>
                      <Td num>{percent(r.cleared, decided)}</Td>
                      <Td num>{percent(r.no_show, decided)}</Td>
                    </tr>
                  );
                })}
              </Table>
            )}
          </Section>

          <Section title="By company status">
            <Table head={["Status", "Jobs", "Openings", "Final selects"]}>
              {d.statuses.map((s) => (
                <tr key={s.name}>
                  <Td>{s.name}</Td>
                  <Td num>{n(s.jobs)}</Td>
                  <Td num>{n(s.openings)}</Td>
                  <Td num>{n(s.selects)}</Td>
                </tr>
              ))}
            </Table>
          </Section>

          <div className="grid gap-6 lg:grid-cols-2">
            {(["pc", "crm"] as const).map((role) => (
              <Section key={role} title={role === "pc" ? "By PC" : "By CRM"}>
                <Table head={["Name", "Jobs", "Openings", "Final selects", "Need follow-up"]}>
                  {d.team[role].map((t) => (
                    <tr key={t.name}>
                      <Td>{t.name}</Td>
                      <Td num>{t.jobs}</Td>
                      <Td num>{n(t.openings)}</Td>
                      <Td num>{n(t.selects)}</Td>
                      <Td num>{t.follow_up}</Td>
                    </tr>
                  ))}
                </Table>
              </Section>
            ))}
          </div>

          <Section title="Week by week" aside="By the week a job came in">
            <Table head={["Week starting", "Jobs", "Openings", "Applied", "Shortlisted"]}>
              {d.weeks.map((w) => (
                <tr key={w.week}>
                  <Td>
                    {new Date(`${w.week}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" })}
                    <div aria-hidden className="mt-1 h-1.5 rounded bg-primary" style={{ width: `${(100 * w.applied) / Math.max(1, ...d.weeks.map((x) => x.applied))}%` }} />
                  </Td>
                  <Td num>{w.jobs}</Td>
                  <Td num>{n(w.openings)}</Td>
                  <Td num>{n(w.applied)}</Td>
                  <Step value={w.shortlisted} before={w.applied} />
                </tr>
              ))}
            </Table>
          </Section>

          <Section title="Shortlisted 2 or more times, never selected" aside={`${n(repeat)} students`}>
            <p className="mb-2 text-sm">
              {(Object.entries(d.repeat_shortlisted) as [Type, number][]).map(([type, count]) => `${typeName(type)} ${n(count)}`).join(" · ")}
            </p>
            <Link to="/students" className="text-sm text-primary hover:underline">Open Students and choose "Shortlisted 2+ times, not selected"</Link>
          </Section>
        </>
      )}
    </>
  );
}
