import { keepPreviousData, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";
import { api, download, qs } from "../api";
import { Button, Empty, ErrorNote, Input, Loading, PageHeader, Pager, Select, Table, Td } from "../components/ui";
import { SINCE, useMonth } from "../month";
import { Swatch, typeName, type Type } from "./CompanyFunnel";

const LIMIT = 50;
const ROUNDS = ["Screening", "Assignment / assessment", "Technical", "HR"];

type Student = {
  mobile: string;
  name: string;
  type: Type;
  applied: number;
  shortlisted: number;
  shared: number;
  rejected: number;
  selected: number;
  cleared: number;
  last: string;
  jobs: { job: string; title: string; stage: string; result: string; round: string; skills: string[] }[];
};

/** "Shared with company · Rejected in Technical". */
function outcome(j: Student["jobs"][number]) {
  if (!j.result) return j.stage;
  const result = j.result === "No Show" ? "No show" : j.result;
  return `${j.stage} · ${result}${j.round ? ` in ${j.round}` : ""}`;
}

export function HiringStudentsPage() {
  const { month, values, extra } = useMonth();
  const [search, setSearch] = useState("");
  const [channel, setChannel] = useState("");
  const [params] = useSearchParams(); // links from Insights open a ready-made list
  const [show, setShow] = useState(params.get("show") ?? "");
  const [sort, setSort] = useState(params.get("sort") ?? "");
  const [unplaced, setUnplaced] = useState(params.get("unplaced") === "1");
  const [activeDays, setActiveDays] = useState("");
  const [failedIn, setFailedIn] = useState("");
  const [minApplied, setMinApplied] = useState("1");
  const [skip, setSkip] = useState(0);
  useEffect(() => setSkip(0), [month, extra]);
  const filters = { since: SINCE, month, ...values, q: search, channel, show, failed_in: failedIn, min_applied: Math.max(1, Number.parseInt(minApplied, 10) || 1), active_days: Math.max(0, Number.parseInt(activeDays, 10) || 0), sort, unplaced: unplaced || undefined };
  const query = qs({ ...filters, skip, limit: LIMIT });
  const q = useQuery({
    queryKey: ["students-synced", query],
    queryFn: () => api<{ total: number; items: Student[] }>(`/api/v1/funnel/students${query}`),
    placeholderData: keepPreviousData,
    retry: false,
  });
  const save = useMutation({ mutationFn: () => download("/api/v1/funnel/students.csv", filters, "students.csv") });
  const change = (set: (v: string) => void) => (e: { target: { value: string } }) => {
    set(e.target.value);
    setSkip(0);
  };

  return (
    <>
      <PageHeader title="Students" sub="One row per mobile number, across jobs in the work log from 19 Nov 2026. The skill, company and status filters above decide which jobs are counted. Activity goes by the date of the newest job a student applied to." />
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Input className="max-w-xs" type="search" placeholder="Search name or mobile…" aria-label="Search students" value={search} onChange={change(setSearch)} />
        <Select className="max-w-52" aria-label="Product" value={channel} onChange={change(setChannel)}>
          <option value="">All products</option>
          {(["Academy", "External", "Intensive", "Not recorded"] as Type[]).map((t) => <option key={t} value={t}>{typeName(t)}</option>)}
        </Select>
        <Select className="max-w-72" aria-label="How far they got" value={show} onChange={change(setShow)}>
          <option value="">Any stage</option>
          <option value="never_shortlisted">Applied, never shortlisted</option>
          <option value="shortlisted">Shortlisted</option>
          <option value="not_shared">Shortlisted, never shared</option>
          <option value="shared">Shared with a company</option>
          <option value="waiting">Shared, no round result yet</option>
          <option value="in_process">Shared, rounds in process</option>
          <option value="rejected">Rejected in a round</option>
          <option value="no_show">Did not show up for a round</option>
          <option value="prospects">Shortlisted before, not selected yet</option>
          <option value="never_selected">Shortlisted 2+ times, not selected</option>
          <option value="selected">Selected</option>
        </Select>
        <Select className="max-w-60" aria-label="Round failed" value={failedIn} onChange={change(setFailedIn)}>
          <option value="">Failed in any round or none</option>
          {ROUNDS.map((r) => <option key={r} value={r}>Rejected or absent in {r}</option>)}
        </Select>
        <label className="flex items-center gap-2 whitespace-nowrap text-sm text-muted">
          Applied to at least
          <Input className="w-20!" type="number" min={1} aria-label="Minimum jobs applied to" value={minApplied} onChange={change(setMinApplied)} />
          jobs
        </label>
        <label className="flex items-center gap-2 whitespace-nowrap text-sm text-muted">
          Active in the last
          <Input className="w-20!" type="number" min={1} placeholder="any" aria-label="Active in the last days" value={activeDays} onChange={change(setActiveDays)} />
          days
        </label>
        <label className="flex items-center gap-2 text-sm text-muted">
          <input type="checkbox" checked={unplaced} onChange={(e) => { setUnplaced(e.target.checked); setSkip(0); }} />
          Leave out selected students
        </label>
        <Select className="max-w-60" aria-label="Sort students" value={sort} onChange={change(setSort)}>
          <option value="">Sort: furthest first</option>
          <option value="prospects">Sort: best track record</option>
          <option value="recent">Sort: most recently active</option>
          <option value="applied">Sort: most applications</option>
        </Select>
        <span className="ml-auto flex items-center gap-3">
          {q.data && <span className="num text-sm text-muted">{q.data.total.toLocaleString("en-IN")} students</span>}
          <Button onClick={() => save.mutate()} disabled={save.isPending || !q.data?.total}>Download list</Button>
        </span>
      </div>
      {save.error && <ErrorNote error={save.error} />}
      {q.isLoading ? <Loading /> : q.error ? <ErrorNote error={q.error} /> : !q.data?.items.length ? <Empty title="No student matches" /> : (
        <>
          <Table head={["Name", "Mobile", "Product", "Applied", "Shortlisted", "Shared", "Rounds cleared", "Rejected or absent", "Newest job", "Jobs and how far they got"]}>
            {q.data.items.map((s) => (
              <tr key={s.mobile}>
                <Td className="align-top">{s.name || <span className="text-faint">–</span>}</Td>
                <Td className="num align-top">{s.mobile}</Td>
                <Td className="align-top"><span className="flex items-center gap-1.5 whitespace-nowrap"><Swatch type={s.type} />{typeName(s.type)}</span></Td>
                <Td num className="align-top">{s.applied}</Td>
                <Td num className="align-top">{s.shortlisted}</Td>
                <Td num className="align-top">{s.shared}</Td>
                <Td num className="align-top">{s.cleared}</Td>
                <Td num className="align-top">{s.rejected}</Td>
                <Td className="whitespace-nowrap align-top">{s.last ? new Date(`${s.last}T00:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "–"}</Td>
                <Td>
                  <div className="max-h-28 overflow-y-auto">
                    {s.jobs.map((j) => (
                      <div key={j.job}>
                        <Link to={`/company-funnel?job=${encodeURIComponent(j.job)}`} className="text-primary hover:underline">{j.title}</Link>
                        <span className={j.stage === "Selected" ? "font-semibold text-good" : j.result === "Rejected" || j.result === "No Show" ? "font-semibold text-bad" : "text-muted"}> · {outcome(j)}</span>
                        {j.skills.length > 0 && <span className="text-xs text-faint"> ({j.skills.join(", ")})</span>}
                      </div>
                    ))}
                  </div>
                </Td>
              </tr>
            ))}
          </Table>
          <Pager total={q.data.total} skip={skip} limit={LIMIT} onChange={setSkip} />
        </>
      )}
    </>
  );
}
