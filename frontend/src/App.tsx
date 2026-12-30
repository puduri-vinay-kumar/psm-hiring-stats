import { lazy } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import { useAuth } from "./auth";
import { Layout } from "./components/Layout";
import { Loading } from "./components/ui";
import { HiringCompaniesPage } from "./pages/HiringCompanies";
import { HiringStudentsPage } from "./pages/HiringStudents";
import { ChannelsPage } from "./pages/Channels";
import { InsightsPage } from "./pages/Insights";
import { CompanyFunnelPage } from "./pages/CompanyFunnel";
import { LoginPage } from "./pages/Login";
import { SettingsPage } from "./pages/Settings";
import { WorkLogPage } from "./pages/WorkLog";

// Pages outside the menu load only when opened, which keeps the first load small.
const CompanyPage = lazy(() => import("./pages/Companies").then((m) => ({ default: m.CompanyPage })));
const ConflictsPage = lazy(() => import("./pages/Conflicts").then((m) => ({ default: m.ConflictsPage })));
const JobPage = lazy(() => import("./pages/Job").then((m) => ({ default: m.JobPage })));
const JobsPage = lazy(() => import("./pages/Jobs").then((m) => ({ default: m.JobsPage })));
const NewAnalysisPage = lazy(() => import("./pages/NewAnalysis").then((m) => ({ default: m.NewAnalysisPage })));
const StudentPage = lazy(() => import("./pages/Student").then((m) => ({ default: m.StudentPage })));

export function App() {
  const { user, ready, offline, can } = useAuth();
  if (!ready) return <div className="p-8"><Loading label={offline ? "The server is not reachable yet. It may be starting up; trying again…" : "Loading…"} /></div>;
  if (!user) return <LoginPage />;
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<Navigate to="/products" replace />} />
        <Route path="analyses/new" element={can("editor") ? <NewAnalysisPage /> : <Navigate to="/" />} />
        <Route path="analyses/:id" element={<NewAnalysisPage />} />
        <Route path="jobs" element={<JobsPage />} />
        <Route path="jobs/:jobId" element={<JobPage />} />
        <Route path="companies" element={<HiringCompaniesPage />} />
        <Route path="companies/:name" element={<CompanyPage />} />
        <Route path="students" element={<HiringStudentsPage />} />
        <Route path="students/:id" element={<StudentPage />} />
        <Route path="conflicts" element={<ConflictsPage />} />
        <Route path="company-funnel" element={<CompanyFunnelPage />} />
        <Route path="products" element={<ChannelsPage />} />
        <Route path="insights" element={<InsightsPage />} />
        <Route path="channels" element={<Navigate to="/products" replace />} />
        <Route path="work-log" element={<WorkLogPage />} />
        <Route path="settings" element={<SettingsPage />} />
        <Route path="*" element={<Navigate to="/" />} />
      </Route>
    </Routes>
  );
}
