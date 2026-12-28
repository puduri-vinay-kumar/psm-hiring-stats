import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../api";
import { Button, ErrorNote, Loading, Note, PageHeader, Section, Table, Td } from "../components/ui";
import { Swatch, typeName, type Funnel, type Job, type Type } from "./CompanyFunnel";

const SINCE = "2026-11-19";
const CHANNELS: Type[] = ["Academy", "External", "Intensive"];
const STEPS = ["Applied (TA)", "Resume shortlisted", "Shared with company", "Final selects"];
const anchor = (type: Type) => `channel-${type.toLowerCase()}`;
const n = (value: number) => value.toLocaleString("en-IN");

type Loaded = Job & { data?: Funnel; error?: string };

/** Openings per job, counting a job listed on two work log rows once. */
function openings(jobs: Funnel["jobs"]) {
  const perJob = new Map(jobs.map((j) => [j.id || j.name, Number.parseInt(j.openings, 10)]));
  const known = [...perJob.values()].filter(Number.isFinite);
  return known.length ? known.reduce((a, b) => a + b, 0) : null;
}

const sum = (values: (number | null)[]) => {
  const known = values.filter((v): v is number => v !== null);
  return known.length ? n(known.reduce((a, b) => a + b, 0)) : "–";
};

export function ChannelsPage() {
  const client = useQueryClient();
  const [loaded, setLoaded] = useState<Loaded[]>([]);
  const [waiting, setWaiting] = useState("");
  const [round, setRound] = useState(0);
  const list = useQuery({
    queryKey: ["funnel-jobs", SINCE],
    queryFn: () => api<Job[]>(`/api/v1/funnel?since=${SINCE}`),
    staleTime: 60_000,
    retry: false,
  });

  // One job at a time: reading them all at once would hit Google's per-minute limit.
  useEffect(() => {
    if (!list.data) return;
    let stopped = false;
    const pause = () => new Promise((done) => setTimeout(done, 20_000));
    (async () => {
      setLoaded([]);
      for (const job of list.data) {
        const url = `/api/v1/funnel/company?since=${SINCE}&name=${encodeURIComponent(job.company)}&job=${encodeURIComponent(job.job)}`;
        for (let attempt = 0; !stopped; attempt++) {
          try {
            const data = await client.fetchQuery({ queryKey: ["funnel", job.company, job.job, SINCE], queryFn: () => api<Funnel>(url), staleTime: 600_000, retry: false });
            if (!stopped) setLoaded((done) => [...done, { ...job, data }]);
            break;
          } catch (error) {
            // 429: Google's read limit. 0: the server is restarting or briefly away.
            if (error instanceof ApiError && (error.status === 429 || error.status === 0) && attempt < 6) {
              setWaiting(error.status === 429 ? "Waiting for Google's read limit to clear…" : "Waiting for the server…");
              await pause();
              setWaiting("");
              continue;
            }
            if (!stopped) setLoaded((done) => [...done, { ...job, error: error instanceof Error ? error.message : "Could not load." }]);
            break;
          }
        }
        if (stopped) return;
      }
    })();
    return () => {
      stopped = true;
    };
  }, [list.data, client, round]);

  const total = list.data?.length ?? 0;
  const done = loaded.length;
  const jobs = loaded.filter((c): c is Loaded & { data: Funnel } => !!c.data);
  const problems = loaded.flatMap((c) => (c.error ? [`${c.title}: ${c.error}`] : c.data!.problems.map((p) => `${c.title}: ${p}`)));

  function refresh() {
    client.removeQueries({ queryKey: ["funnel"] });
    setRound((r) => r + 1);
  }

  return (
    <>
      <PageHeader
        title="Channels"
        sub="Jobs in the work log from 19 Nov 2026, one row per Job ID, split by student type."
        actions={<Button onClick={refresh} disabled={!list.data || done < total}>Reload</Button>}
      />
      {list.isLoading ? <Loading label="Opening the work log…" /> : list.error ? <ErrorNote error={list.error} /> : (
        <>
          {done < total && (
            <Loading label={`Read ${done} of ${total} jobs. ${waiting || "Totals grow as more load."}`} />
          )}
          <nav className="mb-6 flex flex-wrap gap-4 text-sm" aria-label="Channels">
            {CHANNELS.map((type) => <a key={type} href={`#${anchor(type)}`} className="text-primary hover:underline">{typeName(type)}</a>)}
          </nav>

          {CHANNELS.map((type) => {
            const count = (c: { data: Funnel }, step: number) => c.data.stages[step].split?.[type] ?? null;
            return (
              <div key={type} id={anchor(type)}>
                <Section
                  title={<span className="flex items-center gap-2"><Swatch type={type} />{typeName(type)}</span>}
                  aside={`${jobs.length} jobs`}
                >
                  <Table head={["Job", "Job ID", "Openings", ...STEPS]}>
                    {jobs.map((c) => (
                      <tr key={`${c.company} ${c.job}`}>
                        <Td><Link to={`/company-funnel?job=${encodeURIComponent(c.job)}`} className="text-primary hover:underline">{c.title}</Link></Td>
                        <Td className="num whitespace-nowrap text-muted">{c.job.slice(0, 8)}</Td>
                        <Td num>{openings(c.data.jobs) ?? "–"}</Td>
                        {STEPS.map((step, i) => <Td key={step} num>{count(c, i) === null ? "–" : n(count(c, i)!)}</Td>)}
                      </tr>
                    ))}
                    <tr className="bg-sunken font-semibold">
                      <Td>Total</Td>
                      <Td />
                      <Td num>{sum(jobs.map((c) => openings(c.data.jobs)))}</Td>
                      {STEPS.map((step, i) => <Td key={step} num>{sum(jobs.map((c) => count(c, i)))}</Td>)}
                    </tr>
                  </Table>
                </Section>
              </div>
            );
          })}

          <div className="mb-4">
            <Note>
              Not in any channel, because the sheets don't record their type:{" "}
              {STEPS.map((step, i) => `${step} ${sum(jobs.map((c) => c.data.stages[i].split?.["Not recorded"] ?? null))}`).join(" · ")}
            </Note>
          </div>

          <p className="mb-4 text-xs text-muted">
            Openings are per job, shared by all channels. "–" means there is no sheet or value to read. Intensive Offline students are left out,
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
