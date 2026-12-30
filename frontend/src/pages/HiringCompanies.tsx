import { useQueries, useQuery } from "@tanstack/react-query";
import { Fragment, useState } from "react";
import { Link } from "react-router-dom";
import { api } from "../api";
import { Empty, ErrorNote, Input, Loading, Note, PageHeader, Select, Table, Td } from "../components/ui";
import { SINCE, useMonth } from "../month";
import { openings, SkillTags, typeName, type Funnel, type Job, type Type } from "./CompanyFunnel";

const n = (value: number) => value.toLocaleString("en-IN");

export function HiringCompaniesPage() {
  const { month, extra } = useMonth();
  const [search, setSearch] = useState("");
  const [channel, setChannel] = useState<Type | "">("");
  const list = useQuery({ queryKey: ["funnel-jobs", SINCE, month, extra], queryFn: () => api<Job[]>(`/api/v1/funnel?since=${SINCE}&month=${month}${extra}`), retry: false });
  const names = [...new Set((list.data ?? []).map((j) => j.company))];
  const url = (name: string) => `/api/v1/funnel/company?since=${SINCE}&month=${month}${extra}&name=${encodeURIComponent(name)}`;
  const results = useQueries({
    queries: names.map((name) => ({ queryKey: ["funnel", name, "all", SINCE, month, extra], queryFn: () => api<Funnel>(url(name)) })),
  });
  // A company with several JDs also gets one line of figures for each of them.
  const split = (list.data ?? []).filter((j) => list.data!.filter((o) => o.company === j.company).length > 1);
  const perJob = useQueries({
    queries: split.map((j) => ({
      queryKey: ["funnel", j.company, j.job, SINCE, month, extra],
      queryFn: () => api<Funnel>(`${url(j.company)}&job=${encodeURIComponent(j.job)}`),
    })),
  });
  const jobData = new Map(split.map((j, i) => [`${j.company} ${j.job}`, perJob[i].data]));
  const fetched = [...results, ...perJob];
  const waiting = fetched.filter((r) => r.isPending).length;
  const failed = [...results.map((r, i) => [names[i], r.error] as const), ...perJob.map((r, i) => [split[i].title, r.error] as const)].filter(([, error]) => error);
  const [result, setResult] = useState("");
  const [sort, setSort] = useState("");
  /** A stage's count for the chosen product; null when there is no sheet. */
  const at = (data: Funnel | undefined, step: number) => {
    const stage = data?.stages[step];
    return !stage || stage.total === null ? null : channel ? stage.split![channel] : stage.total;
  };
  const fits: Record<string, (data: Funnel | undefined) => boolean> = {
    selects: (d) => (at(d, 3) ?? 0) > 0,
    no_selects: (d) => (at(d, 2) ?? 0) > 0 && !at(d, 3),
    not_shared: (d) => at(d, 2) === 0,
    no_sheet: (d) => !!d && at(d, 2) === null,
  };
  const rows = names
    .map((name, i) => ({ name, data: results[i].data, jobs: list.data!.filter((j) => j.company === name) }))
    .filter((r) => r.name.toLowerCase().includes(search.trim().toLowerCase()) && (!result || fits[result](r.data)));
  if (sort) {
    const value = (data: Funnel | undefined) => (sort === "openings" ? (data && openings(data.jobs)) ?? -1 : at(data, Number(sort)) ?? -1);
    rows.sort((a, b) => value(b.data) - value(a.data));
  }

  const figures = (data: Funnel | undefined) => (
    <>
      <Td num>{(data && openings(data.jobs)) ?? "–"}</Td>
      {[0, 1, 2, 3].map((step) => {
        const value = at(data, step);
        return <Td key={step} num>{value === null ? "–" : n(value)}</Td>;
      })}
    </>
  );
  // A sheet with several tabs (one per role or batch) also gets a line for each.
  const tabLines = (data: Funnel | undefined) => (data && data.tabs.length > 1 ? data.tabs : []).map((t, i) => (
    <tr key={`tab ${i}`} className="text-muted">
      <Td className="pl-8">Tab</Td>
      <Td>{t.name.trim()}{!t.counted && " (not counted)"}</Td>
      <Td>{""}</Td>
      <Td num>–</Td>
      <Td num>–</Td>
      <Td num>–</Td>
      {[t.shared, t.selects].map((stage) => <Td key={stage.label} num>{n((channel ? stage.split?.[channel] : stage.total) ?? 0)}</Td>)}
    </tr>
  ));
  const jobLink = (j: Job) => (
    <Link to={`/company-funnel?job=${encodeURIComponent(j.job)}`} className="whitespace-nowrap text-primary hover:underline">
      {j.role ? `${j.role} · ` : ""}Job {j.job.slice(0, 8)}
    </Link>
  );

  return (
    <>
      <PageHeader title="Companies" sub="Every company in the work log from 19 Nov 2026. A company with several JDs shows each one separately." />
      {list.isLoading ? <Loading /> : list.error ? <ErrorNote error={list.error} /> : (
        <>
          <div className="mb-3 flex flex-wrap gap-2">
            <Input className="max-w-xs" type="search" placeholder="Search companies…" aria-label="Search companies" value={search} onChange={(e) => setSearch(e.target.value)} />
            <Select className="max-w-60" aria-label="Product" value={channel} onChange={(e) => setChannel(e.target.value as Type | "")}>
              <option value="">All students</option>
              {(["Academy", "External", "Intensive", "Not recorded"] as Type[]).map((t) => <option key={t} value={t}>{typeName(t)}</option>)}
            </Select>
            <Select className="max-w-72" aria-label="Result" value={result} onChange={(e) => setResult(e.target.value)}>
              <option value="">Any result</option>
              <option value="selects">Has final selects</option>
              <option value="no_selects">Shared, no selects yet</option>
              <option value="not_shared">Nothing shared yet</option>
              <option value="no_sheet">No company sheet</option>
            </Select>
            <Select className="max-w-60" aria-label="Sort by" value={sort} onChange={(e) => setSort(e.target.value)}>
              <option value="">Newest first</option>
              <option value="openings">Most openings</option>
              <option value="0">Most applied</option>
              <option value="2">Most shared</option>
              <option value="3">Most final selects</option>
            </Select>
          </div>
          {waiting > 0 && <Loading label={`Loading ${fetched.length - waiting} of ${fetched.length}… "–" fills in as each one arrives.`} />}
          {failed.length > 0 && (
            <div className="mb-3">
              <Note tone="bad">
                Some figures could not be loaded, so they show as "–". Reload the page to try again.
                <ul className="list-disc pl-5">{failed.map(([name, error], i) => <li key={i}>{name}: {error!.message}</li>)}</ul>
              </Note>
            </div>
          )}
          {!rows.length ? (waiting > 0 ? null : <Empty title="No company matches" />) : (
            <Table head={["Company", "JD", "Status", "Openings", "Applied (TA)", "Resume shortlisted", "Shared with company", "Final selects"]}>
              {rows.map((r) => (
                <Fragment key={r.name}>
                  <tr className={r.jobs.length > 1 ? "bg-sunken font-semibold" : ""}>
                    <Td className="font-medium">{r.name}</Td>
                    <Td>{r.jobs.length > 1 ? `All ${r.jobs.length} JDs` : <>{jobLink(r.jobs[0])}<SkillTags skills={r.jobs[0].skills} /></>}</Td>
                    <Td className="whitespace-nowrap">{[...new Set(r.jobs.map((j) => j.status))].join(", ")}</Td>
                    {figures(r.data)}
                  </tr>
                  {tabLines(r.data)}
                  {r.jobs.length > 1 && r.jobs.map((j) => (
                    <tr key={j.job}>
                      <Td className="pl-8 text-muted">{j.latest}</Td>
                      <Td>{jobLink(j)}<SkillTags skills={j.skills} /></Td>
                      <Td className="whitespace-nowrap">{j.status}</Td>
                      {figures(jobData.get(`${j.company} ${j.job}`))}
                    </tr>
                  ))}
                </Fragment>
              ))}
            </Table>
          )}
          <p className="mt-3 text-xs text-muted">
            "All JDs" counts a person once, so the JD lines can add up to more. "–" means there is no sheet to read it from.
          </p>
        </>
      )}
    </>
  );
}
