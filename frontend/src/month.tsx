import { useQuery } from "@tanstack/react-query";
import { createContext, useContext, useState, type ReactNode } from "react";
import { useLocation } from "react-router-dom";
import { api } from "./api";
import { Select } from "./components/ui";

/** Products, Companies and Students cover jobs from this date. */
export const SINCE = "2026-11-19";

/** "2026-11" -> "Nov 2026". */
export const monthName = (month: string) => new Date(`${month}-01T00:00:00`).toLocaleDateString("en-GB", { month: "short", year: "numeric" });

type Key = "company" | "status" | "pc" | "crm" | "skill";
type Values = Record<Key, string>;
const NONE: Values = { company: "", status: "", pc: "", crm: "", skill: "" };

const Month = createContext({
  month: "",
  setMonth: (_: string) => {},
  values: NONE,
  setValues: (_: Values) => {},
});
/** Which job filters each page offers. A filter a page does not show is not applied there. */
const ON_PAGE: Record<string, Key[]> = {
  "/insights": ["status", "company", "pc", "skill"],
  "/products": ["status", "company", "skill"],
  "/companies": ["status", "pc", "crm", "skill"], // company is the page's own search box
  "/students": ["company", "status", "skill"],
  "/company-funnel": ["company", "status", "pc", "skill"],
  "/work-log": ["company", "status", "pc", "crm"],
};

/** The month and filters as they apply to the current page. */
export function useMonth() {
  const state = useContext(Month);
  const shown = ON_PAGE[useLocation().pathname] ?? [];
  const values = { ...NONE };
  for (const key of shown) values[key] = state.values[key];
  const extra = shown.filter((k) => values[k]).map((k) => `&${k}=${encodeURIComponent(values[k])}`).join("");
  return { ...state, shown, values, extra, stored: state.values };
}

function savedFilters(): Values {
  try {
    return { ...NONE, ...JSON.parse(sessionStorage.getItem("job-filters") ?? "{}") };
  } catch {
    return NONE; // unreadable: start without filters
  }
}

/** The chosen month and job filters are shared by every page. */
export function MonthProvider({ children }: { children: ReactNode }) {
  const [month, set] = useState(() => sessionStorage.getItem("month") ?? "");
  const [values, setAll] = useState<Values>(savedFilters);
  const setMonth = (value: string) => {
    sessionStorage.setItem("month", value);
    set(value);
  };
  const setValues = (value: Values) => {
    sessionStorage.setItem("job-filters", JSON.stringify(value));
    setAll(value);
  };
  return <Month.Provider value={{ month, setMonth, values, setValues }}>{children}</Month.Provider>;
}

const LABELS: Record<Key, [string, string]> = {
  company: ["companies", "All companies"],
  status: ["statuses", "Any status"],
  pc: ["pcs", "Any PC"],
  crm: ["crms", "Any CRM"],
  skill: ["skills", "Any skill"],
};

/** Company, status, PC and CRM choices, taken from the work log. */
function JobFilters({ since }: { since: string }) {
  const { month, setMonth, values, setValues, shown, stored } = useMonth();
  const q = useQuery({
    queryKey: ["funnel-options", since],
    queryFn: () => api<Record<string, string[]>>(`/api/v1/funnel/options${since ? `?since=${since}` : ""}`),
    retry: false,
  });
  return (
    <>
      {shown.map((key) => {
        const [list, all] = LABELS[key];
        const options = [...(q.data?.[list] ?? [])];
        if (values[key] && !options.includes(values[key])) options.push(values[key]);
        return (
          <Select key={key} className="w-42!" aria-label={all} value={values[key]} onChange={(e) => setValues({ ...stored, [key]: e.target.value })}>
            <option value="">{all}</option>
            {options.map((o) => <option key={o} value={o}>{o}</option>)}
          </Select>
        );
      })}
      {(month || shown.some((k) => values[k])) && (
        <button type="button" className="text-primary hover:underline" onClick={() => { setMonth(""); setValues(NONE); }}>Clear</button>
      )}
    </>
  );
}

export function MonthFilter() {
  const { month, setMonth } = useMonth();
  const path = useLocation().pathname;
  const limited = ["/insights", "/products", "/companies", "/students"].includes(path);
  const q = useQuery({
    queryKey: ["funnel-months", limited],
    queryFn: () => api<{ months: string[] }[]>(`/api/v1/funnel${limited ? `?since=${SINCE}` : ""}`),
    retry: false,
  });
  if (path === "/settings") return null;
  const months = [...new Set((q.data ?? []).flatMap((j) => j.months ?? []))].sort();
  if (month && !months.includes(month)) months.push(month); // keep showing what is chosen
  return (
    <div className="mr-auto flex flex-wrap items-center gap-2 text-sm text-muted">
      <label className="flex items-center gap-2">
      Month
      <Select className="w-44!" value={month} onChange={(e) => setMonth(e.target.value)}>
        <option value="">All months</option>
        {months.sort().map((m) => <option key={m} value={m}>{monthName(m)}{limited && m === SINCE.slice(0, 7) && " (from 19th)"}</option>)}
      </Select>
      </label>
      <JobFilters since={limited ? SINCE : ""} />
    </div>
  );
}
