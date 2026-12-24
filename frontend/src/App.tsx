import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDownRight,
  ArrowUpRight,
  Bell,
  BriefcaseBusiness,
  BookOpen,
  Check,
  ChevronDown,
  CircleHelp,
  Clock3,
  FileText,
  Globe2,
  LayoutDashboard,
  ListChecks,
  ScrollText,
  Plus,
  Search,
  Settings2,
  Sparkles,
  UserRound,
} from "lucide-react";
import {
  Area,
  AreaChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
  Bar,
  BarChart,
} from "recharts";

import {
  getSettings,
  getJobs,
  getApplications,
  getDashboardSummary,
  getProfile,
  getUpdateCheck,
  getPendingActions,
  getStatus,
  connectPendingActionEvents,
  decideTailoredResume,
  resolvePendingAction,
  type Job,
  type PendingAction,
  type PendingActionDecision,
} from "./api";
import SetupWizard from "./SetupWizard";
import WorkspacePage from "./WorkspacePages";
import PendingActionModal from "./PendingActionModal";
import { ApplicationsPage, JobsPage, LogsPage, ManualApplyPage, NeedsAttentionPage } from "./DashboardPages";

const navigation = [
  { label: "Overview", icon: LayoutDashboard },
  { label: "Jobs", icon: Search },
  { label: "Applications", icon: BriefcaseBusiness },
  { label: "Manual Apply", icon: Plus },
  { label: "Needs Attention", icon: ListChecks },
  { label: "Resumes", icon: FileText },
  { label: "Tailoring", icon: Sparkles },
  { label: "Profile", icon: UserRound },
  { label: "Q&A bank", icon: BookOpen },
  { label: "Accounts", icon: Globe2 },
  { label: "Logs", icon: ScrollText },
];

function initials(name: string) {
  return name
    .split(" ")
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

function activityFor(jobs: Job[]) {
  const now = new Date();
  return Array.from({ length: 7 }, (_, index) => {
    const date = new Date(now);
    date.setDate(now.getDate() - (6 - index));
    const dateKey = date.toDateString();
    return {
      day: date.toLocaleDateString("en", { weekday: "short" }),
      jobs: jobs.filter((job) => new Date(job.created_at).toDateString() === dateKey).length,
    };
  });
}

function App() {
  const queryClient = useQueryClient();
  const [page, setPage] = useState("Overview");
  const [setupComplete, setSetupComplete] = useState(false);
  const [activeAction, setActiveAction] = useState<PendingAction | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const handledActions = useRef(new Set<number>());
  const statusQuery = useQuery({ queryKey: ["status"], queryFn: getStatus });
  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: getSettings });
  const jobsQuery = useQuery({ queryKey: ["jobs"], queryFn: getJobs });
  const applicationsQuery = useQuery({ queryKey: ["applications"], queryFn: getApplications });
  const dashboardQuery = useQuery({ queryKey: ["dashboard"], queryFn: getDashboardSummary });
  const profileQuery = useQuery({ queryKey: ["profile"], queryFn: getProfile });
  const updateQuery = useQuery({ queryKey: ["update-check"], queryFn: getUpdateCheck, staleTime: 60 * 60 * 1000 });
  const actionsQuery = useQuery({
    queryKey: ["pending-actions"],
    queryFn: getPendingActions,
    refetchInterval: 15000,
  });
  useEffect(() => {
    if (activeAction) {
      const latest = actionsQuery.data?.find((action) => action.id === activeAction.id);
      if (latest) {
        if (latest !== activeAction) setActiveAction(latest);
      } else if (actionsQuery.isSuccess) {
        handledActions.current.add(activeAction.id);
        setActiveAction(null);
      }
      return;
    }
    const next = actionsQuery.data?.find((action) => !handledActions.current.has(action.id));
    if (next) setActiveAction(next);
  }, [actionsQuery.data, actionsQuery.isSuccess, activeAction]);
  useEffect(() => {
    const socket = connectPendingActionEvents((event) => {
      void queryClient.invalidateQueries({ queryKey: ["pending-actions"] });
      void queryClient.invalidateQueries({ queryKey: ["status"] });
      if (event.event === "pending_action.created" && event.pending_action) {
        setToast(`${event.pending_action.title} needs your attention.`);
      } else if (
        event.event === "pending_action.updated" &&
        event.pending_action?.status === "timed_out"
      ) {
        setToast("A review timed out; the job flow was stopped for safety.");
      }
    });
    socket.onclose = () => {
      void queryClient.invalidateQueries({ queryKey: ["pending-actions"] });
    };
    return () => socket.close();
  }, [queryClient]);
  const resolveAction = useMutation<
    unknown,
    Error,
    {
      id: number;
      decision: PendingActionDecision;
      answer: string;
      actionType?: string;
      tailoredResumeId?: number;
    }
  >({
    mutationFn: ({
      id,
      decision,
      answer,
      actionType,
      tailoredResumeId,
    }: {
      id: number;
      decision: PendingActionDecision;
      answer: string;
      actionType?: string;
      tailoredResumeId?: number;
    }) =>
      actionType === "tailored_resume_review" && tailoredResumeId
        ? decideTailoredResume(
            tailoredResumeId,
            decision === "answer" ? "approve" : "reject",
          )
        : resolvePendingAction(id, decision, answer),
    onSuccess: (_action, variables) => {
      handledActions.current.add(variables.id);
      setActiveAction((current) => current?.id === variables.id ? null : current);
      setToast(
        variables.decision === "stop"
          ? "This application flow was stopped."
          : variables.decision === "skip"
            ? "Pending action skipped."
            : "Your response was saved.",
      );
      void queryClient.invalidateQueries({ queryKey: ["pending-actions"] });
      void queryClient.invalidateQueries({ queryKey: ["status"] });
    },
    onError: (error) => setToast(error instanceof Error ? error.message : "Could not save your response."),
  });
  const resolveActionFromModal = useCallback(
    (decision: PendingActionDecision, answer: string) => {
      if (activeAction) resolveAction.mutate({
        id: activeAction.id,
        decision,
        answer,
        actionType: activeAction.action_type,
        tailoredResumeId: Number(activeAction.details.tailored_resume_id) || undefined,
      });
    },
    [activeAction, resolveAction],
  );

  const jobs = jobsQuery.data ?? [];
  const applications = applicationsQuery.data ?? [];
  const activity = useMemo(() => activityFor(jobs), [jobs]);
  const hasActivity = activity.some((day) => day.jobs > 0);
  const connectionError = statusQuery.isError || jobsQuery.isError || actionsQuery.isError;
  const actionCount = statusQuery.data?.pending_actions ?? 0;
  const jobCount = statusQuery.data?.jobs ?? 0;
  const applicationCount = statusQuery.data?.applications ?? 0;
  const recentJobs = [...jobs].slice(0, 4);
  const wizardComplete =
    setupComplete ||
    settingsQuery.data?.some(
      (setting) => setting.key === "wizard_complete" && setting.value === true,
    ) === true;
  const themeValue = settingsQuery.data?.find((setting) => setting.key === "theme")?.value;
  useEffect(() => {
    document.documentElement.dataset.theme = themeValue === "dark" ? "dark" : "light";
  }, [themeValue]);
  const profileFields = profileQuery.data
    ? [profileQuery.data.full_name, profileQuery.data.email, profileQuery.data.phone, profileQuery.data.location, profileQuery.data.headline, profileQuery.data.summary, profileQuery.data.linkedin_url, profileQuery.data.portfolio_url]
    : [];
  const profileStrength = profileFields.length
    ? Math.round((profileFields.filter(Boolean).length / profileFields.length) * 100)
    : 0;
  const applicationStatuses = Object.entries(
    applications.reduce<Record<string, number>>((counts, application) => {
      counts[application.status] = (counts[application.status] ?? 0) + 1;
      return counts;
    }, {}),
  ).map(([status, count]) => ({ status: status.replaceAll("_", " "), applications: count }));

  if (settingsQuery.isSuccess && !wizardComplete) {
    return <SetupWizard onComplete={() => setSetupComplete(true)} />;
  }

  return (
    <div className="min-h-screen bg-[#f7f9fc] text-ink" data-theme={themeValue === "dark" ? "dark" : "light"}>
      <aside className="fixed inset-y-0 left-0 z-20 hidden w-[248px] flex-col overflow-y-auto border-r border-slate-200/80 bg-white px-5 py-6 lg:flex">
        <a href="#" className="flex items-center gap-3 px-1">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-accent text-white shadow-lg shadow-blue-200">
            <Sparkles size={20} strokeWidth={2.4} />
          </span>
          <span className="text-[19px] font-bold tracking-tight">ApplyPilot</span>
        </a>
        <p className="mb-3 mt-10 px-2 text-[10px] font-bold uppercase tracking-[0.16em] text-slate-400">
          Workspace
        </p>
        <nav className="space-y-1">
          {navigation.map(({ label, icon: Icon }) => {
            const active = page === label;
            return <button
              key={label}
              type="button"
              onClick={() => setPage(label)}
              className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] font-medium ${
                active
                  ? "bg-blue-50 text-accent"
                  : "text-slate-500 transition hover:bg-slate-50 hover:text-ink"
              }`}
            >
              <Icon size={17} strokeWidth={1.8} />
              {label}
              {label === "Applications" && applicationCount > 0 && (
                <span className="ml-auto rounded-full bg-slate-100 px-2 py-0.5 text-[11px] text-slate-500">
                  {applicationCount}
                </span>
              )}
            </button>;
          })}
        </nav>
        <p className="mb-3 mt-9 px-2 text-[10px] font-bold uppercase tracking-[0.16em] text-slate-400">
          Preferences
        </p>
        <nav className="space-y-1">
          <button type="button" onClick={() => setPage("Search settings")} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] font-medium ${page === "Search settings" ? "bg-blue-50 text-accent" : "text-slate-500 hover:bg-slate-50"}`}>
            <Settings2 size={17} strokeWidth={1.8} />
            Search settings
          </button>
          <button type="button" onClick={() => setPage("Settings")} className={`flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left text-[13px] font-medium ${page === "Settings" ? "bg-blue-50 text-accent" : "text-slate-500 hover:bg-slate-50"}`}>
            <Settings2 size={17} strokeWidth={1.8} />
            Settings
          </button>
          <a href="#" className="flex items-center gap-3 rounded-lg px-3 py-2.5 text-[13px] font-medium text-slate-500 hover:bg-slate-50">
            <CircleHelp size={17} strokeWidth={1.8} />
            Help & support
          </a>
        </nav>
        <div className="mt-auto rounded-xl border border-slate-100 bg-slate-50 p-3.5">
          <div className="mb-2 flex items-center gap-2 text-[12px] font-semibold">
            <span className={`h-2 w-2 rounded-full ${statusQuery.data?.database === "connected" ? "bg-emerald-500" : "bg-amber-400"}`} />
            {statusQuery.data?.database === "connected" ? "Workspace ready" : "Starting workspace"}
          </div>
          <p className="text-[11px] leading-relaxed text-slate-500">
            Your application data stays securely on this device.
          </p>
        </div>
      </aside>

      <main className="lg:pl-[248px]">
        <nav aria-label="Workspace navigation" className="flex gap-1 overflow-x-auto border-b border-slate-200/80 bg-white px-3 py-2 lg:hidden">
          {[...navigation.map(({ label }) => label), "Search settings", "Settings"].map((label) => (
            <button key={label} type="button" onClick={() => setPage(label)} className={`shrink-0 rounded-md px-3 py-2 text-[10px] font-semibold ${page === label ? "bg-blue-50 text-accent" : "text-slate-500 hover:bg-slate-50"}`}>{label}</button>
          ))}
        </nav>
        <header className="sticky top-0 z-10 flex h-[68px] items-center justify-between border-b border-slate-200/80 bg-white/90 px-5 backdrop-blur sm:px-8">
          <div className="flex items-center gap-2 text-[13px] text-slate-400">
            Workspace <span className="text-slate-300">/</span>{" "}
            <span className="font-semibold text-ink">{page}</span>
          </div>
          <div className="flex items-center gap-3">
            <button
              type="button"
              aria-label={`${actionCount} notifications`}
              onClick={() => {
                const action = actionsQuery.data?.find((item) => item.status === "pending");
                if (action) setActiveAction(action);
              }}
              className="relative grid h-9 w-9 place-items-center rounded-lg text-slate-500 hover:bg-slate-100"
            >
              <Bell size={18} />
              {actionCount > 0 && <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-rose-500 ring-2 ring-white" />}
            </button>
            <div className="hidden h-7 w-px bg-slate-200 sm:block" />
            <button type="button" className="flex items-center gap-2.5 rounded-lg py-1 pl-1 pr-1.5 hover:bg-slate-50">
              <span className="grid h-8 w-8 place-items-center rounded-full bg-[#e7edff] text-[11px] font-bold text-accent">AP</span>
              <span className="hidden text-left sm:block">
                <span className="block text-[12px] font-semibold leading-4">My workspace</span>
                <span className="block text-[10px] leading-4 text-slate-400">Personal account</span>
              </span>
              <ChevronDown size={14} className="hidden text-slate-400 sm:block" />
            </button>
          </div>
        </header>
        {(updateQuery.isError || updateQuery.data?.update_available || updateQuery.data?.checked) && (
          <div className={`flex flex-wrap items-center justify-between gap-2 px-5 py-2 text-[11px] sm:px-8 ${updateQuery.data?.update_available ? "bg-blue-50 text-blue-800" : updateQuery.isError || updateQuery.data?.checked === false ? "bg-amber-50 text-amber-800" : "bg-emerald-50/70 text-emerald-800"}`}>
            <span>{updateQuery.data?.update_available ? `ApplyPilot ${updateQuery.data.latest_version} is available (current ${updateQuery.data.current_version}).` : updateQuery.isError || updateQuery.data?.checked === false ? "The update check could not reach GitHub." : `ApplyPilot ${updateQuery.data?.current_version} · update check complete.`}</span>
            {updateQuery.data?.update_available && updateQuery.data.url && <a className="font-semibold underline" href={updateQuery.data.url} target="_blank" rel="noreferrer">View release</a>}
            {(updateQuery.isError || updateQuery.data?.checked === false) && <button className="font-semibold underline" onClick={() => void updateQuery.refetch()}>Retry</button>}
          </div>
        )}

        {page === "Overview" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9">
          <div className="mb-7 flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="mb-2 text-[12px] font-medium text-slate-400">
                {new Date().toLocaleDateString("en", { weekday: "long", month: "long", day: "numeric" })}
              </p>
              <h1 className="text-[27px] font-bold tracking-tight sm:text-[30px]">Your overview</h1>
              <p className="mt-1.5 text-[13px] text-slate-500">
                A clear view of your job search, all in one place.
              </p>
            </div>
            <button
              type="button"
              onClick={() => setPage("Jobs")}
              className="inline-flex h-10 items-center gap-2 rounded-lg bg-accent px-4 text-[12px] font-semibold text-white shadow-sm shadow-blue-200 transition hover:bg-blue-700"
            >
              <Plus size={16} />
              Start a job search
            </button>
          </div>

          {connectionError && (
            <div role="status" className="mb-5 rounded-lg border border-amber-200 bg-amber-50 px-4 py-3 text-[12px] text-amber-800">
              The local API is not available yet. Start the backend to load your workspace.
            </div>
          )}

          <section aria-label="Application summary" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
            <StatCard title="Jobs found" value={jobCount} detail="Across your job searches" icon={Search} tint="blue" trend="Explore roles" />
            <StatCard title="Applications" value={applicationCount} detail="Jobs you’re tracking" icon={BriefcaseBusiness} tint="violet" trend="Keep it moving" />
            <StatCard title="Awaiting review" value={actionCount} detail="Need your attention" icon={Clock3} tint="amber" trend={actionCount ? "Review now" : "All caught up"} />
            <StatCard title="Profile strength" value={`${profileStrength}%`} detail="Profile completeness" icon={Sparkles} tint="green" trend={profileStrength >= 80 ? "Looking good" : "Complete profile"} />
          </section>

          <section className="mt-5 grid gap-5 xl:grid-cols-[minmax(0,1.65fr)_minmax(300px,0.9fr)]">
            <div className="rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-[14px] font-bold">Job search activity</h2>
                  <p className="mt-1 text-[11px] text-slate-400">New jobs added over the last 7 days</p>
                </div>
                <span className="rounded-md border border-slate-200 px-2.5 py-1.5 text-[10px] font-medium text-slate-500">Last 7 days</span>
              </div>
              <div className="relative mt-5 h-[218px]">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={activity} margin={{ top: 4, right: 8, bottom: 0, left: -22 }}>
                    <defs>
                      <linearGradient id="activityFill" x1="0" y1="0" x2="0" y2="1">
                        <stop offset="0%" stopColor="#3569e8" stopOpacity={0.16} />
                        <stop offset="100%" stopColor="#3569e8" stopOpacity={0.01} />
                      </linearGradient>
                    </defs>
                    <CartesianGrid vertical={false} stroke="#edf0f5" />
                    <XAxis dataKey="day" axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 10 }} dy={8} />
                    <YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 10 }} />
                    <Tooltip contentStyle={{ borderRadius: 8, border: "1px solid #e2e8f0", fontSize: 12 }} />
                    <Area type="monotone" dataKey="jobs" name="Jobs found" stroke="#3569e8" strokeWidth={2} fill="url(#activityFill)" />
                  </AreaChart>
                </ResponsiveContainer>
                {!hasActivity && !jobsQuery.isLoading && (
                  <div className="pointer-events-none absolute inset-0 flex items-center justify-center">
                    <p className="rounded-lg bg-white/85 px-4 py-2 text-[11px] text-slate-400">
                      Your job search activity will appear here.
                    </p>
                  </div>
                )}
              </div>
            </div>

            <div className="rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6">
              <div className="mb-4 flex items-start justify-between">
                <div>
                  <h2 className="text-[14px] font-bold">Needs your attention</h2>
                  <p className="mt-1 text-[11px] text-slate-400">A quick review keeps things moving</p>
                </div>
                {actionCount > 0 && <span className="rounded-full bg-amber-50 px-2 py-1 text-[10px] font-semibold text-amber-700">{actionCount} pending</span>}
              </div>
              <div className="space-y-3">
                {(actionsQuery.data ?? []).slice(0, 3).map((action) => (
                  <div key={action.id} className="rounded-lg border border-slate-100 bg-slate-50/70 p-3.5">
                    <p className="text-[12px] font-semibold">{action.title}</p>
                    <p className="mt-1 line-clamp-2 text-[11px] leading-relaxed text-slate-500">{action.message || action.action_type}</p>
                    <button
                      type="button"
                      disabled={resolveAction.isPending}
                      onClick={() => resolveAction.mutate({ id: action.id, decision: "skip", answer: "" })}
                      className="mt-2 inline-flex items-center gap-1.5 text-[10px] font-semibold text-accent hover:text-blue-800 disabled:opacity-50"
                    >
                      <Check size={13} /> Mark reviewed
                    </button>
                  </div>
                ))}
                {!actionsQuery.isLoading && (actionsQuery.data?.length ?? 0) === 0 && (
                  <div className="flex min-h-[160px] flex-col items-center justify-center text-center">
                    <span className="mb-3 grid h-10 w-10 place-items-center rounded-full bg-emerald-50 text-emerald-600"><Check size={19} /></span>
                    <p className="text-[12px] font-semibold">You’re all caught up</p>
                    <p className="mt-1 max-w-[210px] text-[11px] leading-relaxed text-slate-400">Anything that needs your review will show up here.</p>
                  </div>
                )}
              </div>
            </div>
          </section>

          <section className="mt-5 rounded-xl border border-slate-200/80 bg-white shadow-card">
            <div className="flex items-center justify-between border-b border-slate-100 px-5 py-4 sm:px-6">
              <div>
                <h2 className="text-[14px] font-bold">Recently discovered jobs</h2>
                <p className="mt-1 text-[11px] text-slate-400">Your latest opportunities, ready to explore</p>
              </div>
              <button type="button" onClick={() => setPage("Jobs")} className="text-[11px] font-semibold text-accent hover:text-blue-800">View all</button>
            </div>
            {recentJobs.length > 0 ? (
              <div className="divide-y divide-slate-100">
                {recentJobs.map((job) => (
                  <div key={job.id} className="flex flex-wrap items-center justify-between gap-3 px-5 py-3.5 sm:px-6">
                    <div className="flex min-w-0 items-center gap-3">
                      <span className="grid h-9 w-9 shrink-0 place-items-center rounded-lg bg-blue-50 text-[12px] font-bold text-accent">{initials(job.company || job.title)}</span>
                      <div className="min-w-0">
                        <p className="truncate text-[12px] font-semibold">{job.title || "Untitled role"}</p>
                        <p className="mt-0.5 truncate text-[11px] text-slate-400">{job.company || "Company not listed"}{job.location ? ` · ${job.location}` : ""}</p>
                      </div>
                    </div>
                    <div className="flex items-center gap-4">
                      {job.match_score !== null && <span className="hidden text-[11px] font-semibold text-emerald-600 sm:block">{Math.round(job.match_score)}% match</span>}
                      <span className="rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-medium capitalize text-slate-500">{job.status}</span>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="flex min-h-[140px] flex-col items-center justify-center px-6 text-center">
                <span className="mb-3 grid h-10 w-10 place-items-center rounded-xl bg-slate-50 text-slate-400"><BriefcaseBusiness size={19} /></span>
                <p className="text-[12px] font-semibold">Your next opportunity starts here</p>
                <p className="mt-1 max-w-sm text-[11px] leading-relaxed text-slate-400">Jobs you discover will appear here. Kick off a search whenever you’re ready.</p>
              </div>
            )}
          </section>

          <section className="mt-5 grid gap-5 xl:grid-cols-2">
            <div className="rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6">
              <h2 className="text-[14px] font-bold">Jobs by platform</h2>
              <p className="mt-1 text-[11px] text-slate-400">Where your opportunities were discovered</p>
              {Object.keys(dashboardQuery.data?.jobs_by_source ?? {}).length ? <div className="mt-4 h-[210px]"><ResponsiveContainer width="100%" height="100%"><BarChart data={Object.entries(dashboardQuery.data?.jobs_by_source ?? {}).map(([platform, total]) => ({ platform, jobs: total }))} margin={{ top: 8, right: 12, left: -20, bottom: 0 }}><CartesianGrid vertical={false} stroke="#edf0f5" /><XAxis dataKey="platform" axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 10 }} /><YAxis allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 10 }} /><Tooltip /><Bar dataKey="jobs" fill="#3569e8" radius={[5, 5, 0, 0]} /></BarChart></ResponsiveContainer></div> : <p className="py-12 text-center text-[11px] text-slate-400">Platform totals will appear after your first search.</p>}
            </div>
            <div className="rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6">
              <h2 className="text-[14px] font-bold">Application pipeline</h2>
              <p className="mt-1 text-[11px] text-slate-400">Your applications by current status</p>
              {applicationStatuses.length ? <div className="mt-4 h-[210px]"><ResponsiveContainer width="100%" height="100%"><BarChart data={applicationStatuses} layout="vertical" margin={{ top: 4, right: 12, left: 8, bottom: 0 }}><CartesianGrid horizontal={false} stroke="#edf0f5" /><XAxis type="number" allowDecimals={false} axisLine={false} tickLine={false} tick={{ fill: "#94a3b8", fontSize: 10 }} /><YAxis type="category" dataKey="status" width={90} axisLine={false} tickLine={false} tick={{ fill: "#64748b", fontSize: 10 }} /><Tooltip /><Bar dataKey="applications" fill="#8063dc" radius={[0, 5, 5, 0]} /></BarChart></ResponsiveContainer></div> : <p className="py-12 text-center text-[11px] text-slate-400">Your application pipeline will appear here.</p>}
            </div>
          </section>

          <p className="mt-6 text-center text-[10px] text-slate-400">
            Your workspace is local to this device. Take it one application at a time.
          </p>
        </div>         : page === "Jobs" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><JobsPage onManualApply={() => setPage("Manual Apply")} onSearchSettings={() => setPage("Search settings")} /></div>
          : page === "Applications" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><ApplicationsPage /></div>
          : page === "Manual Apply" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><ManualApplyPage onCreated={() => setPage("Applications")} /></div>
          : page === "Needs Attention" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><NeedsAttentionPage onReview={setActiveAction} /></div>
          : page === "Logs" ? <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><LogsPage /></div>
          : <div className="mx-auto max-w-[1400px] px-5 py-8 sm:px-8 sm:py-9"><WorkspacePage page={page as "Profile" | "Q&A bank" | "Resumes" | "Tailoring" | "Search settings" | "Settings" | "Accounts"} /></div>}
      </main>
      {activeAction && (
        <PendingActionModal
          action={activeAction}
          busy={resolveAction.isPending}
          error={resolveAction.error instanceof Error ? resolveAction.error.message : null}
          onResolve={resolveActionFromModal}
        />
      )}
      {toast && (
        <div
          className="fixed bottom-5 right-5 z-[60] flex max-w-sm items-start gap-3 rounded-xl border border-slate-200 bg-white px-4 py-3 shadow-xl"
          role="status"
        >
          <span className="mt-0.5 h-2 w-2 shrink-0 rounded-full bg-amber-500" />
          <p className="flex-1 text-[12px] leading-relaxed text-slate-700">{toast}</p>
          <button
            type="button"
            aria-label="Dismiss notification"
            onClick={() => setToast(null)}
            className="text-slate-400 hover:text-slate-700"
          >
            ×
          </button>
        </div>
      )}
    </div>
  );
}

function StatCard({
  title,
  value,
  detail,
  icon: Icon,
  tint,
  trend,
}: {
  title: string;
  value: number | string;
  detail: string;
  icon: typeof Search;
  tint: "blue" | "violet" | "amber" | "green";
  trend: string;
}) {
  const colors = {
    blue: "bg-blue-50 text-blue-600",
    violet: "bg-violet-50 text-violet-600",
    amber: "bg-amber-50 text-amber-600",
    green: "bg-emerald-50 text-emerald-600",
  }[tint];
  const hasTrend = trend === "Explore roles" || trend === "Review now";

  return (
    <div className="rounded-xl border border-slate-200/80 bg-white p-5 shadow-card">
      <div className="flex items-center justify-between">
        <p className="text-[11px] font-medium text-slate-500">{title}</p>
        <span className={`grid h-8 w-8 place-items-center rounded-lg ${colors}`}><Icon size={16} strokeWidth={1.8} /></span>
      </div>
      <div className="mt-3 flex items-end justify-between gap-2">
        <div>
          <p className="text-[27px] font-bold leading-none tracking-tight">{value}</p>
          <p className="mt-2 text-[10px] text-slate-400">{detail}</p>
        </div>
        <span className={`mb-0.5 flex items-center gap-0.5 text-[10px] font-medium ${hasTrend ? "text-accent" : "text-slate-400"}`}>
          {hasTrend && (trend === "Review now" ? <ArrowDownRight size={12} /> : <ArrowUpRight size={12} />)}
          {trend}
        </span>
      </div>
    </div>
  );
}

export default App;
