import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { api } from "../api";
import { monthName, useMonth } from "../month";
import { CompanySheet } from "./CompanySheet";
import { Button, Empty, ErrorNote, Input, Loading, PageHeader, Select, Table, Tabs, Td } from "../components/ui";
import { InternalSheet, type Job } from "./InternalSheet";

type Sheet = { sheet_url: string; tabs: { name: string; columns: string[]; rows: string[][] }[] };

/** "02 Dec 2026" or "Dec 2, 2026" -> "Dec 2026". */
function monthOf(date: string) {
  const m = /(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b.*?(\d{4})/i.exec(date);
  return m ? `${m[1][0].toUpperCase()}${m[1].slice(1).toLowerCase()} ${m[2]}` : "";
}

/** The "Company Status" cell as the dashboard labels it (same rule as the API). */
function statusLabel(text: string) {
  const value = text.trim().toLowerCase();
  if (!value) return "Not set";
  if (value.includes("prog")) return "Hiring in Progress";
  const known: Record<string, string> = { "hiring done": "Hiring Done", "not hired": "Not Hired", "yet to start": "Yet to start" };
  return known[value] ?? text.trim();
}

/** Turn web links inside a cell into clickable links. */
function Cell({ text }: { text: string }) {
  return (
    <>
      {text.split(/(https?:\/\/\S+)/g).map((part, i) =>
        /^https?:\/\//.test(part) ? (
          <a key={i} href={part} target="_blank" rel="noreferrer" title={part} className="text-primary hover:underline">Open link</a>
        ) : (
          part
        ),
      )}
    </>
  );
}

export function WorkLogPage() {
  const q = useQuery({ queryKey: ["worklog"], queryFn: () => api<Sheet>("/api/v1/worklog"), staleTime: 60_000, retry: false });
  const [picked, setPicked] = useState("");
  const [search, setSearch] = useState("");
  const [completion, setCompletion] = useState("");
  const { month, values } = useMonth();
  const [job, setJob] = useState<Job | null>(null);

  const [company, setCompany] = useState<Job | null>(null);

  const tab = q.data?.tabs.find((t) => t.name === picked) ?? q.data?.tabs[0];
  const needle = search.trim().toLowerCase();

  // Job tools appear on the Shortlisting tab only.
  const col = (name: string) => (tab?.name === "Shortlisting" ? tab.columns.indexOf(name) : -1);
  const sheetCol = col("Internal Sheets");
  const companyCol = col("Company Sheet");
  // Other tabs name their date column differently; a tab without one is not filtered.
  const monthCol = tab?.columns.findIndex((c) => /date/i.test(c)) ?? -1;
  const shownMonth = month ? monthName(month) : "";
  // The job filters apply to tabs that have the matching column.
  const matches = (cells: string[]) =>
    (
      [
        ["Company Name", values.company, (v: string) => v.split(" - ")[0].trim()],
        ["Company Status", values.status, statusLabel],
        ["PC", values.pc, (v: string) => v.trim()],
        ["CRM", values.crm, (v: string) => v.trim()],
      ] as const
    ).every(([name, wanted, read]) => {
      const i = tab?.columns.indexOf(name) ?? -1;
      return !wanted || i < 0 || read(cells[i]) === wanted;
    });
  const doneCol = tab?.columns.indexOf("Completion Status") ?? -1;
  const doneValues = doneCol < 0 ? [] : [...new Set(tab!.rows.map((cells) => cells[doneCol].trim() || "Not set"))].sort();
  const all = tab?.rows.map((cells, index) => ({ cells, index })) ?? [];
  const rows = all.filter(
    ({ cells }) =>
      matches(cells) &&
      (doneCol < 0 || !completion || (cells[doneCol].trim() || "Not set") === completion) &&
      (monthCol < 0 || !shownMonth || monthOf(cells[monthCol]) === shownMonth) &&
      (!needle || cells.some((c) => c.toLowerCase().includes(needle))),
  );

  return (
    <>
      <PageHeader
        title="Work log"
        sub="Saved from your Google Sheet. Edit it there, then sync."
        actions={
          <>
            {q.data && <a href={q.data.sheet_url} target="_blank" rel="noreferrer" className="self-center text-sm text-primary hover:underline">Open in Google Sheets</a>}
          </>
        }
      />
      {q.isLoading ? <Loading label="Loading…" /> : q.error ? <ErrorNote error={q.error} /> : !tab ? (
        <Empty title="The sheet has no tabs" />
      ) : (
        <>
          <Tabs value={tab.name} onChange={setPicked} items={q.data!.tabs.map((t) => ({ id: t.name, label: t.name }))} />
          <div className="mb-3 flex flex-wrap items-center justify-between gap-3">
            <div className="flex flex-wrap gap-2">
            <Input type="search" className="max-w-xs" placeholder="Search this tab" aria-label="Search this tab" value={search} onChange={(e) => setSearch(e.target.value)} />
            {doneCol >= 0 && (
              <Select className="max-w-60" aria-label="Task completion" value={completion} onChange={(e) => setCompletion(e.target.value)}>
                <option value="">Any task completion</option>
                {doneValues.map((v) => <option key={v} value={v}>{v}</option>)}
              </Select>
            )}
            </div>
            <span className="num text-sm text-muted">{rows.length} of {tab.rows.length} rows</span>
          </div>
          {!rows.length ? <Empty title={needle ? "No matching rows" : "This tab is empty"} /> : (
            <Table head={sheetCol < 0 ? tab.columns : ["Internal sheet", "Company sheet", ...tab.columns]}>
              {rows.map(({ cells, index }) => (
                <tr key={index}>
                  {sheetCol >= 0 && (
                    <Td className="align-top">
                      {cells[sheetCol].includes("docs.google.com/spreadsheets") ? (
                        <Button className="whitespace-nowrap" onClick={() => setJob({ row: index, company: cells[col("Company Name")] ?? "Internal sheet", logged: cells[col("Output candidates count")] ?? "" })}>View sheet</Button>
                      ) : "–"}
                    </Td>
                  )}
                  {sheetCol >= 0 && (
                    <Td className="align-top">
                      {cells[companyCol]?.includes("docs.google.com/spreadsheets") ? (
                        <Button className="whitespace-nowrap" onClick={() => setCompany({ row: index, company: cells[col("Company Name")] ?? "Company sheet", logged: cells[col("Selects")] ?? "" })}>View profiles</Button>
                      ) : "–"}
                    </Td>
                  )}
                  {cells.map((cell, j) => (
                    <Td key={j} className="align-top">
                      <div className="max-h-32 min-w-24 max-w-72 overflow-y-auto whitespace-pre-line break-words"><Cell text={cell} /></div>
                    </Td>
                  ))}
                </tr>
              ))}
            </Table>
          )}
        </>
      )}
      {job && <InternalSheet key={job.row} job={job} onClose={() => setJob(null)} />}
      {company && <CompanySheet key={company.row} job={company} onClose={() => setCompany(null)} />}
    </>
  );
}
