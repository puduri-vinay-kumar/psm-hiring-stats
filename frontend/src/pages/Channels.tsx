import { useQueries, useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { api } from "../api";
import { ErrorNote, Loading, Note, PageHeader, Section, Select, Table, Td } from "../components/ui";
import { useState } from "react";
import { SINCE, useMonth } from "../month";
import { openings, SkillTags, Swatch, typeName, type Funnel, type Job, type Type } from "./CompanyFunnel";

const CHANNELS: Type[] = ["Academy", "External", "Intensive"];
const STEPS = ["Applied (TA)", "Resume shortlisted", "Shared with company", "Final selects"];
const n = (value: number) => value.toLocaleString("en-IN");

type Loaded = Job & { data?: Funnel; error?: string };

const sum = (values: (number | null)[]) => {
  const known = values.filter((v): v is number => v !== null);
  return known.length ? n(known.reduce((a, b) => a + b, 0)) : "–";
};

export function ChannelsPage() {
  const { month, extra } = useMonth();
  const [only, setOnly] = useState<Type | "">("");
  const shown = only ? [only] : CHANNELS;
  const [reached, setReached] = useState("");
  const list = useQuery({ queryKey: ["funnel-jobs", SINCE, month, extra], queryFn: () => api<Job[]>(`/api/v1/funnel?since=${SINCE}&month=${month}${extra}`), retry: false });
  const results = useQueries({
    queries: (list.data ?? []).map((job) => ({
      queryKey: ["funnel", job.company, job.job, SINCE, month, extra],
      queryFn: () => api<Funnel>(`/api/v1/funnel/company?since=${SINCE}&month=${month}${extra}&name=${encodeURIComponent(job.company)}&job=${encodeURIComponent(job.job)}`),
    })),
  });
  const loaded: Loaded[] = (list.data ?? []).map((job, i) => ({ ...job, data: results[i].data, error: results[i].error?.message }));
  const total = loaded.length;
  const done = results.filter((r) => !r.isPending).length;
  const jobs = loaded.filter((c): c is Loaded & { data: Funnel } => !!c.data);
  const problems = loaded.flatMap((c) => (c.error ? [`${c.title}: ${c.error}`] : (c.data?.problems ?? []).map((p) => `${c.title}: ${p}`)));

  return (
    <>
      <PageHeader
        title="Products"
        sub="Jobs in the work log from 19 Nov 2026, one row per Job ID, split by student type."
      />
      {list.isLoading ? <Loading label="Loading…" /> : list.error ? <ErrorNote error={list.error} /> : (
        <>
          {done < total && <Loading label={`Loading ${done} of ${total} jobs…`} />}
          <Select className="mb-6 max-w-60" aria-label="Product" value={only} onChange={(e) => setOnly(e.target.value as Type | "")}>
            <option value="">All products</option>
            {CHANNELS.map((type) => <option key={type} value={type}>{typeName(type)}</option>)}
          </Select>
          <Select className="mb-6 ml-2 max-w-72" aria-label="Stage reached" value={reached} onChange={(e) => setReached(e.target.value)}>
            <option value="">All jobs</option>
            <option value="1">With resume shortlisted</option>
            <option value="2">With profiles shared</option>
            <option value="3">With final selects</option>
            <option value="none">Shortlisted, none shared yet</option>
          </Select>

          {shown.map((type) => {
            const count = (c: { data: Funnel }, step: number) => c.data.stages[step].split?.[type] ?? null;
            // The stage filter looks at this product's own numbers.
            const rows = jobs.filter((c) =>
              !reached ? true : reached === "none" ? (count(c, 1) ?? 0) > 0 && !count(c, 2) : (count(c, Number(reached)) ?? 0) > 0);
            return (
              <div key={type}>
                <Section
                  title={<span className="flex items-center gap-2"><Swatch type={type} />{typeName(type)}</span>}
                  aside={`${rows.length} jobs`}
                >
                  <Table head={["Job", "Job ID", "Status", "Openings", ...STEPS]}>
                    {rows.map((c) => (
                      <tr key={`${c.company} ${c.job}`}>
                        <Td><Link to={`/company-funnel?job=${encodeURIComponent(c.job)}`} className="text-primary hover:underline">{c.title}</Link><SkillTags skills={c.skills} /></Td>
                        <Td className="num whitespace-nowrap text-muted">{c.job.slice(0, 8)}</Td>
                        <Td className="whitespace-nowrap">{c.status}</Td>
                        <Td num>{openings(c.data.jobs) ?? "–"}</Td>
                        {STEPS.map((step, i) => <Td key={step} num>{count(c, i) === null ? "–" : n(count(c, i)!)}</Td>)}
                      </tr>
                    ))}
                    <tr className="bg-sunken font-semibold">
                      <Td>Total</Td>
                      <Td />
                      <Td />
                      <Td num>{sum(rows.map((c) => openings(c.data.jobs)))}</Td>
                      {STEPS.map((step, i) => <Td key={step} num>{sum(rows.map((c) => count(c, i)))}</Td>)}
                    </tr>
                  </Table>
                </Section>
              </div>
            );
          })}

          <div className="mb-4">
            <Note>
              Not in any product, because the sheets don't record their type:{" "}
              {STEPS.map((step, i) => `${step} ${sum(jobs.map((c) => c.data.stages[i].split?.["Not recorded"] ?? null))}`).join(" · ")}
            </Note>
          </div>

          <p className="mb-4 text-xs text-muted">
            A job counts in the month it first appeared in the work log. Openings are per job, shared by all products. "–" means there is no sheet or value to read. Intensive Offline students are left out,
            and a student who applied to two jobs counts in both.
            Company sheets can include earlier batches.
          </p>
          {problems.length > 0 && (
            <Note tone="warn">
              <div className="font-medium">Some data is missing, so counts may be low.</div>
              <ul className="list-disc pl-5">{problems.map((p) => <li key={p}>{p}</li>)}</ul>
            </Note>
          )}
        </>
      )}
    </>
  );
}
