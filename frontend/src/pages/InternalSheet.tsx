import { useMutation, useQuery } from "@tanstack/react-query";
import { api } from "../api";
import { Dialog, ErrorNote, Field, Figure, LabelChip, Loading, Note, Table, Td } from "../components/ui";

type Summary = {
  applied: number;
  shortlisted: number;
  priority: Record<"P1" | "P2" | "P3", number>;
  no_priority: number;
  candidates: { mobile: string; resume: string; priority: string }[];
};

export type Job = { row: number; company: string; logged: string };

/** One job's internal sheet, read directly or from an uploaded .xlsx copy. */
export function InternalSheet({ job, onClose }: { job: Job; onClose: () => void }) {
  const direct = useQuery({ queryKey: ["internal-sheet", job.row], queryFn: () => api<Summary>(`/api/v1/worklog/internal/${job.row}`), retry: false });
  const upload = useMutation({
    mutationFn: (file: File) => {
      const form = new FormData();
      form.set("file", file);
      return api<Summary>("/api/v1/worklog/internal", { method: "POST", form });
    },
  });
  const data = upload.data ?? direct.data;
  // The log records totals as free text, e.g. "Total - 13 P2 - 7 P3 - 6".
  const logged = /total\D*(\d+)/i.exec(job.logged)?.[1];

  return (
    <Dialog open wide onClose={onClose} title={job.company}>
      {direct.isLoading && <Loading label="Opening the internal sheet…" />}
      {direct.error && !upload.data && (
        <div className="mb-4 space-y-3">
          <ErrorNote error={direct.error} />
          <Field label="Or upload a copy" hint="In the job's Google Sheet: File → Download → Microsoft Excel (.xlsx). The file is not saved.">
            <input type="file" accept=".xlsx" className="block w-full text-sm" onChange={(e) => { const f = e.target.files?.[0]; if (f) upload.mutate(f); }} />
          </Field>
          {upload.isPending && <Loading label="Reading the file…" />}
          {upload.error && <ErrorNote error={upload.error} />}
        </div>
      )}
      {data && (
        <>
          <div className="mb-4 flex flex-wrap gap-6">
            <Figure label="Applied (TA)" value={data.applied} />
            <Figure label="Shortlisted (RS)" value={data.shortlisted} />
            <Figure label="P1" value={data.priority.P1} />
            <Figure label="P2" value={data.priority.P2} />
            <Figure label="P3" value={data.priority.P3} />
            {data.no_priority > 0 && <Figure label="No priority" value={data.no_priority} />}
          </div>
          {logged && Number(logged) !== data.shortlisted && (
            <div className="mb-4"><Note tone="warn">Your work log says {logged} shortlisted, but the RS tab has {data.shortlisted}.</Note></div>
          )}
          <Table head={["Mobile", "Priority", "Resume"]} className="max-h-80 overflow-y-auto">
            {data.candidates.map((c, i) => (
              <tr key={i}>
                <Td className="num">{c.mobile || "–"}</Td>
                <Td><LabelChip label={c.priority} /></Td>
                <Td>{/^https?:\/\//i.test(c.resume) ? <a href={c.resume} target="_blank" rel="noreferrer" className="text-primary hover:underline">Open resume</a> : "–"}</Td>
              </tr>
            ))}
          </Table>
        </>
      )}
    </Dialog>
  );
}
