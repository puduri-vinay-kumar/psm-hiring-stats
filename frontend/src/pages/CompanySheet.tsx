import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { Dialog, ErrorNote, Figure, Loading, Table, Tabs, Td } from "../components/ui";
import type { Job } from "./InternalSheet";

type Profiles = {
  profiles: number;
  hired: number;
  skipped: string[];
  tabs: {
    name: string;
    rounds: string[];
    counts: Record<string, number>[];
    candidates: { name: string; mobile: string; resume: string; rounds: string[] }[];
  }[];
};

/** Profiles shared with one company, round by round. */
export function CompanySheet({ job, onClose }: { job: Job; onClose: () => void }) {
  const q = useQuery({ queryKey: ["company-sheet", job.row], queryFn: () => api<Profiles>(`/api/v1/worklog/company/${job.row}`), retry: false });
  const [picked, setPicked] = useState("");
  // "Acme - Java" opens on the Java tab when there is one.
  const role = job.company.split(" - ")[1]?.toLowerCase();
  const tab =
    q.data?.tabs.find((t) => t.name === picked) ??
    q.data?.tabs.find((t) => role && t.name.toLowerCase().includes(role)) ??
    q.data?.tabs[0];

  return (
    <Dialog open wide onClose={onClose} title={job.company}>
      {q.isLoading && <Loading label="Opening the company sheet…" />}
      {q.error && <ErrorNote error={q.error} />}
      {q.data && tab && (
        <>
          <div className="mb-4 flex flex-wrap gap-6">
            <Figure label="Profiles in sheet" value={q.data.profiles} />
            <Figure label="Hired / final selects" value={q.data.hired} />
          </div>
          <p className="mb-3 text-sm text-muted">The sheet covers every role for this company.{job.logged && ` Selects in your work log: ${job.logged}`}</p>
          <Tabs value={tab.name} onChange={setPicked} items={q.data.tabs.map((t) => ({ id: t.name, label: `${t.name.trim()} (${t.candidates.length})` }))} />
          <ul className="mb-3 space-y-1 text-sm">
            {tab.rounds.map((round, i) => {
              const counts = Object.entries(tab.counts[i]);
              return counts.length ? (
                <li key={i}><span className="font-medium">{round}:</span> {counts.map(([status, n]) => `${status} ${n}`).join(" · ")}</li>
              ) : null;
            })}
          </ul>
          <Table head={["Name", "Mobile", "Resume", ...tab.rounds]} className="max-h-80 overflow-y-auto">
            {tab.candidates.map((c, i) => (
              <tr key={i}>
                <Td>{c.name || "–"}</Td>
                <Td className="num">{c.mobile || "–"}</Td>
                <Td>{/^https?:\/\//i.test(c.resume) ? <a href={c.resume} target="_blank" rel="noreferrer" className="text-primary hover:underline">Open resume</a> : "–"}</Td>
                {c.rounds.map((value, j) => <Td key={j}>{value || "–"}</Td>)}
              </tr>
            ))}
          </Table>
          {q.data.skipped.length > 0 && <p className="mt-3 text-sm text-muted">Tabs not shown (no candidate columns): {q.data.skipped.join(", ")}</p>}
        </>
      )}
    </Dialog>
  );
}
