import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { api } from "../api";
import { useAuth } from "../auth";
import { MonthFilter } from "../month";
import { Button, ErrorNote, Note } from "./ui";

type Status = { running: boolean; done: number; total: number; error: string; synced_at: string | null; failed: string[]; undated: string[] };

const when = (iso: string) => new Date(iso).toLocaleString("en-IN", { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });

/** "3 days old", once the saved copy is a day old or more. */
function age(iso: string) {
  const days = Math.floor((Date.now() - new Date(iso).getTime()) / 86_400_000);
  return days < 1 ? "" : `${days} ${days === 1 ? "day" : "days"} old`;
}

/** When the saved copy was made, and the only button that reads Google Sheets. */
export function SyncBar() {
  const { can } = useAuth();
  const client = useQueryClient();
  const q = useQuery({ queryKey: ["sync"], queryFn: () => api<Status>("/api/v1/sync"), refetchInterval: (query) => (query.state.data?.running ? 3000 : 60_000) });
  const start = useMutation({
    mutationFn: () => api<Status>("/api/v1/sync", { method: "POST" }),
    onSuccess: (data) => client.setQueryData(["sync"], data),
  });
  const running = q.data?.running ?? false;

  const s = q.data;

  // Show the new data as soon as a sync ends, whoever started it.
  const last = useRef<string | null | undefined>(undefined);
  const synced = s?.synced_at;
  useEffect(() => {
    if (synced === undefined) return;
    if (last.current !== undefined && last.current !== synced) void client.invalidateQueries({ predicate: (query) => query.queryKey[0] !== "sync" });
    last.current = synced;
  }, [synced, client]);

  return (
    <div className="mb-4 space-y-2">
      <div className="flex flex-wrap items-center justify-end gap-3 text-sm text-muted">
        <MonthFilter />
        <span aria-live="polite">
          {!s ? "" : s.running ? (s.total ? `Syncing ${s.done} of ${s.total} sheets…` : "Syncing…") : s.synced_at ? `Last synced ${when(s.synced_at)}` : "Not synced yet"}
          {s?.synced_at && !s.running && age(s.synced_at) && <span className="font-semibold text-warn"> · {age(s.synced_at)}</span>}
        </span>
        {can("editor") && <Button onClick={() => start.mutate()} disabled={running || start.isPending}>Sync with sheets</Button>}
      </div>
      {start.error && <ErrorNote error={start.error} />}
      {s?.error && <Note tone="bad">{s.error}</Note>}
      {!!s?.undated?.length && !s.running && (
        <Note tone="warn">
          <details>
            <summary>{s.undated.length} work log {s.undated.length === 1 ? "row has" : "rows have"} no readable date, so most pages leave {s.undated.length === 1 ? "it" : "them"} out.</summary>
            <ul className="list-disc pl-5">{s.undated.map((f, i) => <li key={i}>{f}</li>)}</ul>
          </details>
        </Note>
      )}
      {!!s?.failed.length && !s.running && (
        <Note tone="warn">
          <details>
            <summary>{s.failed.length} {s.failed.length === 1 ? "sheet" : "sheets"} couldn't be read in the last sync. The last saved copy is shown, if there is one.</summary>
            <ul className="list-disc pl-5">{s.failed.map((f) => <li key={f}>{f}</li>)}</ul>
          </details>
        </Note>
      )}
    </div>
  );
}
