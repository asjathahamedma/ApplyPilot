import { useEffect, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowUpRight,
  BriefcaseBusiness,
  Download,
  ExternalLink,
  Filter,
  Play,
  Search,
  Square,
  Pause,
} from "lucide-react";
import {
  controlSearchRun,
  createApplication,
  createManualApplication,
  downloadApplicationsCsv,
  getApplications,
  getApplicationScreenshot,
  getJobs,
  getPendingActions,
  getSearchConfigs,
  getSearchRuns,
  getRunLogs,
  getResumes,
  getTailoredResumes,
  downloadResume,
  downloadTailoredResume,
  startApplicationForm,
  startSearchRun,
  updateApplication,
  type Application,
  type ApplicationDraft,
  type Job,
  type PendingAction,
} from "./api";

const field =
  "w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-[12px] outline-none focus:border-blue-400 focus:ring-4 focus:ring-blue-50";
const button =
  "inline-flex items-center justify-center gap-2 rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold text-slate-600 transition hover:bg-slate-50 disabled:cursor-not-allowed disabled:opacity-50";
const primaryButton =
  "inline-flex items-center justify-center gap-2 rounded-lg bg-accent px-3.5 py-2.5 text-[11px] font-semibold text-white transition hover:bg-blue-700 disabled:cursor-not-allowed disabled:opacity-50";

function Header({ title, subtitle, action }: { title: string; subtitle: string; action?: React.ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><p className="mb-1.5 text-[10px] font-bold uppercase tracking-[.15em] text-accent">Workspace</p><h1 className="text-[26px] font-bold tracking-tight">{title}</h1><p className="mt-1.5 text-[12px] text-slate-500">{subtitle}</p></div>{action}</div>;
}

function Panel({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6 ${className}`}>{children}</section>;
}

function EmptyState({ text }: { text: string }) {
  return <div className="py-12 text-center text-[12px] text-slate-400">{text}</div>;
}

export function JobsPage({
  onManualApply,
  onSearchSettings,
}: {
  onManualApply: () => void;
  onSearchSettings: () => void;
}) {
  const client = useQueryClient();
  const jobsQuery = useQuery({ queryKey: ["jobs"], queryFn: getJobs });
  const configsQuery = useQuery({ queryKey: ["search-configs"], queryFn: getSearchConfigs });
  const runsQuery = useQuery({ queryKey: ["search-runs"], queryFn: () => getSearchRuns(20), refetchInterval: 8000 });
  const [search, setSearch] = useState("");
  const [status, setStatus] = useState("all");
  const [source, setSource] = useState("all");
  const [selected, setSelected] = useState<Job | null>(null);
  const [configId, setConfigId] = useState("");
  const [notice, setNotice] = useState("");
  const addToApplications = useMutation({
    mutationFn: (job: Job) => createApplication(job.id, job.job_url ?? ""),
    onSuccess: async () => {
      setNotice("Job added to your applications.");
      await Promise.all([
        client.invalidateQueries({ queryKey: ["applications"] }),
        client.invalidateQueries({ queryKey: ["status"] }),
      ]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not save this job."),
  });
  const launch = useMutation({
    mutationFn: () => startSearchRun({ search_config_id: Number(configId) }),
    onSuccess: async () => {
      setNotice("Job search started.");
      await Promise.all([
        client.invalidateQueries({ queryKey: ["search-runs"] }),
        client.invalidateQueries({ queryKey: ["dashboard"] }),
      ]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not start the search."),
  });
  const control = useMutation({
    mutationFn: ({ id, action }: { id: number; action: "pause" | "resume" | "stop" }) => controlSearchRun(id, action),
    onSuccess: () => client.invalidateQueries({ queryKey: ["search-runs"] }),
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update search controls."),
  });
  const jobs = jobsQuery.data ?? [];
  const sources = [...new Set(jobs.map((job) => job.source ?? "manual"))].sort();
  const statuses = [...new Set(jobs.map((job) => job.status))].sort();
  const filtered = useMemo(() => jobs.filter((job) => {
    const text = `${job.title} ${job.company} ${job.location} ${job.description ?? ""}`.toLowerCase();
    return (!search || text.includes(search.toLowerCase()))
      && (status === "all" || job.status === status)
      && (source === "all" || job.source === source);
  }), [jobs, search, status, source]);
  const activeRun = (runsQuery.data ?? []).find((run) => ["queued", "running", "paused"].includes(run.status));
  const latestRun = runsQuery.data?.[0];
  const enabledConfigs = useMemo(
    () => (configsQuery.data ?? []).filter((config) => config.enabled),
    [configsQuery.data],
  );
  useEffect(() => {
    if (!configId && enabledConfigs.length === 1) {
      setConfigId(String(enabledConfigs[0].id));
    }
  }, [configId, enabledConfigs]);

  return <div className="mx-auto max-w-[1400px]">
    <Header title="Jobs" subtitle="Search, filter, and review the opportunities you have found." action={<button className={primaryButton} onClick={onManualApply}><BriefcaseBusiness size={14} /> Manual apply</button>} />
    <Panel className="mb-5">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <div><h2 className="text-[13px] font-bold">Job search bot</h2><p className="mt-1 text-[11px] text-slate-500">Searches use your saved preferences and pause for any human review.</p></div>
        <div className="flex flex-wrap items-center gap-2">
          <select aria-label="Saved search" className={`${field} min-w-[180px]`} value={configId} onChange={(event) => setConfigId(event.target.value)}>
            <option value="">Choose a saved search</option>{enabledConfigs.map((item) => <option key={item.id} value={item.id}>{item.name}</option>)}
          </select>
          {!activeRun ? <button className={primaryButton} disabled={!configId || launch.isPending} onClick={() => launch.mutate()}><Play size={13} /> Start</button> : <>
            {activeRun.status === "paused" ? <button className={button} disabled={control.isPending} onClick={() => control.mutate({ id: activeRun.id, action: "resume" })}><Play size={13} /> Resume</button> : <button className={button} disabled={control.isPending} onClick={() => control.mutate({ id: activeRun.id, action: "pause" })}><Pause size={13} /> Pause</button>}
            <button className="inline-flex items-center gap-2 rounded-lg border border-rose-200 px-3 py-2 text-[11px] font-semibold text-rose-600 hover:bg-rose-50 disabled:opacity-50" disabled={control.isPending} onClick={() => control.mutate({ id: activeRun.id, action: "stop" })}><Square size={12} /> Stop</button>
          </>}
        </div>
      </div>
      {activeRun && <p className="mt-3 text-[10px] text-slate-500">Run #{activeRun.id} · {activeRun.status} · {activeRun.found_count} found · {activeRun.queued_count} shortlisted</p>}
      {!activeRun && latestRun?.status === "failed" && <p role="alert" className="mt-3 rounded-lg border border-rose-100 bg-rose-50 px-3 py-2.5 text-[11px] text-rose-800">Search failed: {latestRun.error || "No error details were recorded."}</p>}
      {!activeRun && latestRun?.status === "completed" && latestRun.found_count === 0 && <p role="status" className="mt-3 rounded-lg border border-amber-100 bg-amber-50 px-3 py-2.5 text-[11px] text-amber-800">Search completed but found no jobs. Check the keywords, selected platform, and sign-in status.</p>}
      {configsQuery.isSuccess && enabledConfigs.length === 0 && <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-lg border border-amber-100 bg-amber-50 px-3 py-2.5"><p className="text-[11px] text-amber-800">No active search is available. Choose a platform and activate a saved search in Search settings before starting.</p><button type="button" className={button} onClick={onSearchSettings}>Open Search settings</button></div>}
      {configsQuery.isError && <p role="alert" className="mt-3 text-[11px] text-rose-600">{configsQuery.error instanceof Error ? configsQuery.error.message : "Could not load saved searches."}</p>}
      {notice && <p role="status" className="mt-3 text-[11px] text-slate-600">{notice}</p>}
    </Panel>
    <Panel>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-[12px] font-semibold">{filtered.length} opportunities</p>
        <div className="flex flex-wrap gap-2">
          <label className="relative min-w-[200px] flex-1"><Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><input aria-label="Search jobs" className={`${field} pl-9`} value={search} onChange={(event) => setSearch(event.target.value)} placeholder="Search title, company, or location" /></label>
          <label className="relative"><Filter size={13} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-400" /><select aria-label="Filter jobs by status" className={`${field} pl-8`} value={status} onChange={(event) => setStatus(event.target.value)}><option value="all">All statuses</option>{statuses.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></label>
          <select aria-label="Filter jobs by platform" className={`${field} max-w-[150px]`} value={source} onChange={(event) => setSource(event.target.value)}><option value="all">All platforms</option>{sources.map((value) => <option key={value} value={value}>{value}</option>)}</select>
        </div>
      </div>
      {jobsQuery.isLoading ? <EmptyState text="Loading jobs…" /> : filtered.length ? <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-left text-[11px]">
          <thead><tr className="border-b border-slate-100 text-[10px] uppercase tracking-wide text-slate-400"><th className="pb-3 font-semibold">Role</th><th className="pb-3 font-semibold">Platform</th><th className="pb-3 font-semibold">Match</th><th className="pb-3 font-semibold">Status</th><th className="pb-3 font-semibold">Added</th><th /></tr></thead>
          <tbody className="divide-y divide-slate-100">{filtered.map((job) => <tr key={job.id} className="group">
            <td className="py-3 pr-4"><button className="text-left" onClick={() => setSelected(job)}><span className="block font-semibold text-ink group-hover:text-accent">{job.title || "Untitled role"}</span><span className="mt-1 block text-slate-400">{job.company || "Company not listed"}{job.location ? ` · ${job.location}` : ""}</span></button></td>
            <td className="py-3 pr-4 capitalize text-slate-500">{job.source ?? "manual"}</td>
            <td className="py-3 pr-4">{job.match_score == null ? "—" : <span className="font-semibold text-emerald-600">{Math.round(job.match_score)}%</span>}</td>
            <td className="py-3 pr-4"><span className="rounded-full bg-slate-100 px-2 py-1 capitalize text-slate-500">{job.status.replaceAll("_", " ")}</span></td>
            <td className="py-3 pr-4 text-slate-400">{new Date(job.created_at).toLocaleDateString()}</td>
            <td className="py-3 text-right"><button className={button} onClick={() => setSelected(job)}>Details</button></td>
          </tr>)}</tbody>
        </table>
      </div> : <EmptyState text={jobs.length ? "No jobs match these filters." : "Your discovered jobs will appear here."} />}
    </Panel>
    {selected && <div role="dialog" aria-modal="true" aria-label="Job details" className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={() => setSelected(null)}>
      <section className="h-full w-full max-w-xl overflow-y-auto bg-white p-6 shadow-2xl" onClick={(event) => event.stopPropagation()}>
        <div className="flex items-start justify-between gap-3"><div><p className="text-[10px] font-bold uppercase tracking-wider text-accent">{selected.source ?? "manual"} · {selected.status}</p><h2 className="mt-2 text-xl font-bold">{selected.title}</h2><p className="mt-1 text-[12px] text-slate-500">{selected.company}{selected.location ? ` · ${selected.location}` : ""}</p></div><button aria-label="Close job details" className={button} onClick={() => setSelected(null)}>Close</button></div>
        {selected.match_score != null && <p className="mt-5 rounded-lg bg-emerald-50 px-3 py-2 text-[12px] font-semibold text-emerald-700">{Math.round(selected.match_score)}% match</p>}
        <h3 className="mt-6 text-[12px] font-bold">Description</h3><p className="mt-2 whitespace-pre-wrap text-[12px] leading-relaxed text-slate-600">{selected.description || "No description provided."}</p>
        <div className="mt-6 flex flex-wrap gap-2"><button className={primaryButton} disabled={addToApplications.isPending} onClick={() => addToApplications.mutate(selected)}><BriefcaseBusiness size={14} /> Track application</button>{selected.job_url && <a className={button} href={selected.job_url} target="_blank" rel="noreferrer">View listing <ExternalLink size={13} /></a>}</div>
        {addToApplications.isError && <p role="alert" className="mt-3 text-[11px] text-rose-600">{addToApplications.error.message}</p>}
      </section>
    </div>}
  </div>;
}

export function ApplicationsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["applications"], queryFn: getApplications });
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [filter, setFilter] = useState("all");
  const [notice, setNotice] = useState("");
  const update = useMutation({
    mutationFn: ({ id, status }: { id: number; status: string }) => updateApplication(id, { status }),
    onSuccess: () => client.invalidateQueries({ queryKey: ["applications"] }),
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not update application."),
  });
  const apply = useMutation({
    mutationFn: (id: number) => startApplicationForm(id),
    onSuccess: async (result) => {
      setNotice(`Application workflow: ${String(result.status ?? "started").replaceAll("_", " ")}.`);
      await Promise.all([client.invalidateQueries({ queryKey: ["applications"] }), client.invalidateQueries({ queryKey: ["pending-actions"] })]);
    },
    onError: (error) => setNotice(error instanceof Error ? error.message : "Could not start the application."),
  });
  const apps = query.data ?? [];
  const filtered = apps.filter((application) => filter === "all" || application.status === filter);
  const selected = apps.find((application) => application.id === selectedId) ?? null;
  const statuses = [...new Set(apps.map((app) => app.status))];
  return <div className="mx-auto max-w-[1400px]">
    <Header title="Applications" subtitle="Track progress, review saved answers, and export your application history." action={<button className={button} onClick={() => void downloadApplicationsCsv().catch((error) => setNotice(error instanceof Error ? error.message : "CSV export failed."))}><Download size={14} /> Export CSV</button>} />
    {notice && <p role="status" className="mb-4 rounded-lg bg-blue-50 px-3 py-2 text-[11px] text-blue-800">{notice}</p>}
    <Panel>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3"><p className="text-[12px] font-semibold">{filtered.length} tracked applications</p><select className={`${field} max-w-[180px]`} aria-label="Filter applications" value={filter} onChange={(event) => setFilter(event.target.value)}><option value="all">All statuses</option>{statuses.map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></div>
      {query.isLoading ? <EmptyState text="Loading applications…" /> : filtered.length ? <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left text-[11px]">
        <thead><tr className="border-b border-slate-100 text-[10px] uppercase tracking-wide text-slate-400"><th className="pb-3">Role</th><th className="pb-3">Status</th><th className="pb-3">Applied</th><th className="pb-3">Answers</th><th className="pb-3">Updated</th><th /></tr></thead>
        <tbody className="divide-y divide-slate-100">{filtered.map((app) => <tr key={app.id}>
          <td className="py-3 pr-3"><button className="text-left" onClick={() => setSelectedId(app.id)}><span className="block font-semibold text-ink hover:text-accent">{app.job?.title ?? "Job removed"}</span><span className="mt-1 block text-slate-400">{app.job?.company ?? "—"}{app.job?.location ? ` · ${app.job.location}` : ""}</span></button></td>
          <td className="py-3 pr-3"><select aria-label={`Status for ${app.job?.title ?? app.id}`} className="rounded-md border border-slate-200 bg-white px-2 py-1 capitalize" value={app.status} onChange={(event) => update.mutate({ id: app.id, status: event.target.value })}>{["saved", "applying", "applied", "interviewing", "offer", "rejected", "withdrawn", "needs_attention", "stopped"].map((value) => <option key={value} value={value}>{value.replaceAll("_", " ")}</option>)}</select></td>
          <td className="py-3 pr-3 text-slate-500">{app.applied_at ? new Date(app.applied_at).toLocaleDateString() : "—"}</td>
          <td className="py-3 pr-3 text-slate-500">{app.answers.length}</td><td className="py-3 pr-3 text-slate-400">{new Date(app.updated_at).toLocaleDateString()}</td>
          <td className="py-3 text-right"><button className={button} onClick={() => setSelectedId(app.id)}>Details</button></td>
        </tr>)}</tbody></table></div> : <EmptyState text={apps.length ? "No applications match this status." : "Track a job to start your application history."} />}
    </Panel>
    {selected && <ApplicationDetails application={selected} busy={apply.isPending} onApply={() => apply.mutate(selected.id)} onClose={() => setSelectedId(null)} />}
  </div>;
}

function ApplicationDetails({ application, busy, onApply, onClose }: { application: Application; busy: boolean; onApply: () => void; onClose: () => void }) {
  const snapshots = application.form_snapshots ?? [];
  const status = String(application.form_state?.status ?? "");
  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: getResumes });
  const tailoredQuery = useQuery({ queryKey: ["tailored-resumes"], queryFn: getTailoredResumes });
  const baseResume = resumesQuery.data?.find((resume) => resume.is_primary) ?? resumesQuery.data?.[0];
  const tailoredId = Number(application.form_state?.tailored_resume_id);
  const tailored = tailoredQuery.data?.find((resume) => resume.id === tailoredId)
    ?? tailoredQuery.data?.find((resume) => resume.application_id === application.id);
  const [notes, setNotes] = useState(application.notes);
  const [notesNotice, setNotesNotice] = useState("");
  const client = useQueryClient();
  const saveNotes = useMutation({
    mutationFn: () => updateApplication(application.id, { notes }),
    onSuccess: async () => {
      setNotesNotice("Notes saved.");
      await client.invalidateQueries({ queryKey: ["applications"] });
    },
    onError: (error) => setNotesNotice(error instanceof Error ? error.message : "Could not save notes."),
  });
  return <div role="dialog" aria-modal="true" aria-label="Application details" className="fixed inset-0 z-40 flex justify-end bg-slate-900/30" onClick={onClose}>
    <section className="h-full w-full max-w-2xl overflow-y-auto bg-white p-6 shadow-2xl" onClick={(event) => event.stopPropagation()}>
      <div className="flex items-start justify-between gap-3"><div><p className="text-[10px] font-bold uppercase tracking-wider text-accent">Application #{application.id}</p><h2 className="mt-2 text-xl font-bold">{application.job?.title ?? "Job removed"}</h2><p className="mt-1 text-[12px] text-slate-500">{application.job?.company}</p></div><button className={button} onClick={onClose}>Close</button></div>
      <div className="mt-5 flex flex-wrap gap-2">{application.tracking_url && <a className={button} href={application.tracking_url} target="_blank" rel="noreferrer">Open job <ExternalLink size={13} /></a>}<button className={primaryButton} disabled={busy || !application.tracking_url} onClick={onApply}><ArrowUpRight size={14} />{status === "paused" ? "Resume application" : "Start application"}</button></div>
      <h3 className="mb-2 mt-7 text-[12px] font-bold">Resume documents</h3>
      <div className="flex flex-wrap gap-2">
        {baseResume && <button className={button} onClick={() => void downloadResume(baseResume.id, baseResume.original_filename).catch(() => setNotesNotice("Could not download the base resume."))}>Base resume · {baseResume.title} <Download size={12} /></button>}
        {tailored && <button className={button} onClick={() => void downloadTailoredResume(tailored.id).catch(() => setNotesNotice("Could not download the tailored resume."))}>Tailored resume · {tailored.status.replaceAll("_", " ")} <Download size={12} /></button>}
        {!baseResume && !tailored && <p className="text-[11px] text-slate-400">No resume attached yet.</p>}
      </div>
      <h3 className="mb-2 mt-7 text-[12px] font-bold">Application answers <span className="font-normal text-slate-400">({application.answers.length})</span></h3>
      {application.answers.length ? <div className="space-y-2">{application.answers.map((answer) => <div key={answer.id} className="rounded-lg border border-slate-100 p-3"><p className="text-[11px] font-semibold">{answer.question}</p><p className="mt-1 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-600">{answer.answer}</p><p className="mt-2 text-[9px] text-slate-400">Source: {answer.source}</p></div>)}</div> : <p className="text-[11px] text-slate-400">Answers will appear here as the form workflow progresses.</p>}
      <h3 className="mb-2 mt-7 text-[12px] font-bold">Form screenshots</h3>
      {snapshots.length ? <div className="space-y-3">{snapshots.map((snapshot, index) => <div key={`${String(snapshot.step)}-${index}`} className="rounded-lg border border-slate-100 p-3"><p className="mb-2 text-[10px] font-semibold text-slate-500">Step {String(snapshot.step ?? index + 1)} · {String(snapshot.url ?? "")}</p><Screenshot applicationId={application.id} index={index} />{Array.isArray(snapshot.fields) && <ul className="mt-2 space-y-1 text-[10px] text-slate-500">{(snapshot.fields as Record<string, unknown>[]).slice(0, 12).map((item, fieldIndex) => <li key={fieldIndex}>{String(item.label ?? item.name ?? "Field")}: {String(item.value ?? "")}</li>)}</ul>}</div>)}</div> : <p className="text-[11px] text-slate-400">No form screenshots saved yet.</p>}
      <h3 className="mb-2 mt-7 text-[12px] font-bold">Notes</h3><textarea aria-label="Application notes" className={field} rows={4} value={notes} onChange={(event) => setNotes(event.target.value)} placeholder="Referral, next step, or follow-up notes" /><div className="mt-2 flex items-center justify-between"><span role="status" className="text-[10px] text-slate-500">{notesNotice}</span><button className={button} disabled={saveNotes.isPending || notes === application.notes} onClick={() => saveNotes.mutate()}>{saveNotes.isPending ? "Saving…" : "Save notes"}</button></div>
    </section>
  </div>;
}

function Screenshot({ applicationId, index }: { applicationId: number; index: number }) {
  const [src, setSrc] = useState("");
  useEffect(() => {
    let cancelled = false;
    let objectUrl = "";
    setSrc("");
    void getApplicationScreenshot(applicationId, index).then((url) => {
      objectUrl = url;
      if (cancelled) URL.revokeObjectURL(url);
      else setSrc(url);
    }).catch(() => setSrc(""));
    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [applicationId, index]);
  return src ? <img src={src} alt={`Application form step ${index + 1}`} className="max-h-80 w-full rounded-lg border border-slate-100 object-contain object-top" /> : <p className="text-[10px] text-slate-400">Screenshot unavailable.</p>;
}

const emptyDraft: ApplicationDraft = { title: "", company: "", location: "", job_url: "", notes: "" };
export function ManualApplyPage({ onCreated }: { onCreated: () => void }) {
  const client = useQueryClient();
  const [draft, setDraft] = useState(emptyDraft);
  const [message, setMessage] = useState("");
  const create = useMutation({
    mutationFn: createManualApplication,
    onSuccess: async () => {
      await Promise.all([
        client.invalidateQueries({ queryKey: ["applications"] }),
        client.invalidateQueries({ queryKey: ["jobs"] }),
        client.invalidateQueries({ queryKey: ["status"] }),
      ]);
      setDraft(emptyDraft);
      setMessage("Application saved. It is now available in your Applications list.");
      onCreated();
    },
    onError: (error) => setMessage(error instanceof Error ? error.message : "Could not save the application."),
  });
  const set = (key: keyof ApplicationDraft, value: string) => setDraft((current) => ({ ...current, [key]: value }));
  return <div className="mx-auto max-w-[900px]"><Header title="Manual apply" subtitle="Save a role you found yourself, then launch its application form when you are ready." />
    <Panel><div className="grid gap-4 sm:grid-cols-2">
      <label className="text-[11px] font-semibold text-slate-600 sm:col-span-2">Job title<input className={`${field} mt-1.5`} required value={draft.title} onChange={(event) => set("title", event.target.value)} placeholder="e.g. Product designer" /></label>
      <label className="text-[11px] font-semibold text-slate-600">Company<input className={`${field} mt-1.5`} value={draft.company} onChange={(event) => set("company", event.target.value)} /></label>
      <label className="text-[11px] font-semibold text-slate-600">Location<input className={`${field} mt-1.5`} value={draft.location} onChange={(event) => set("location", event.target.value)} placeholder="Remote or city" /></label>
      <label className="text-[11px] font-semibold text-slate-600 sm:col-span-2">Job or application URL<input className={`${field} mt-1.5`} type="url" value={draft.job_url} onChange={(event) => set("job_url", event.target.value)} placeholder="https://…" /></label>
      <label className="text-[11px] font-semibold text-slate-600 sm:col-span-2">Notes<textarea className={`${field} mt-1.5`} rows={4} value={draft.notes} onChange={(event) => set("notes", event.target.value)} placeholder="Referral, follow-up date, or other details" /></label>
    </div><div className="mt-5 flex flex-wrap items-center justify-between gap-3"><p className="text-[10px] text-slate-400">ApplyPilot never submits an application without your explicit approval.</p><button className={primaryButton} disabled={!draft.title.trim() || create.isPending} onClick={() => create.mutate(draft)}>{create.isPending ? "Saving…" : "Save application"}</button></div>
    {message && <p role="status" className="mt-3 text-[11px] text-slate-600">{message}</p>}</Panel>
  </div>;
}

export function NeedsAttentionPage({ onReview }: { onReview: (action: PendingAction) => void }) {
  const query = useQuery({ queryKey: ["pending-actions"], queryFn: getPendingActions, refetchInterval: 10000 });
  const actions = query.data ?? [];
  return <div className="mx-auto max-w-[1000px]"><Header title="Needs attention" subtitle="Review questions, sign-in checks, and application decisions that need your input." />
    {actions.length ? <div className="space-y-3">{actions.map((action) => <Panel key={action.id} className="p-4 sm:p-5"><div className="flex flex-wrap items-start justify-between gap-4"><div className="min-w-0 flex-1"><div className="flex flex-wrap items-center gap-2"><h2 className="text-[13px] font-bold">{action.title}</h2><span className="rounded-full bg-amber-50 px-2 py-0.5 text-[9px] font-semibold capitalize text-amber-700">{action.status}</span></div><p className="mt-2 text-[11px] leading-relaxed text-slate-500">{action.message || action.action_type}</p><p className="mt-2 text-[9px] text-slate-400">{new Date(action.created_at).toLocaleString()}{action.job_id ? ` · Job #${action.job_id}` : ""}</p></div><button className={primaryButton} onClick={() => onReview(action)}>Review</button></div>{action.screenshot && <img src={action.screenshot} alt="Review screenshot" className="mt-3 max-h-52 rounded-lg border border-slate-100 object-contain" />}</Panel>)}</div> : <Panel><EmptyState text={query.isLoading ? "Loading pending actions…" : "Nothing needs your attention right now."} /></Panel>}
  </div>;
}

export function LogsPage() {
  const query = useQuery({ queryKey: ["logs"], queryFn: () => getRunLogs(250), refetchInterval: 15000 });
  const [level, setLevel] = useState("all");
  const entries = (query.data ?? []).filter((entry) => level === "all" || entry.level === level);
  return <div className="mx-auto max-w-[1200px]"><Header title="Logs" subtitle="A local activity record for search, tailoring, and application events." />
    <Panel><div className="mb-4 flex items-center justify-between gap-3"><p className="text-[12px] font-semibold">{entries.length} events</p><select className={`${field} max-w-[160px]`} aria-label="Filter logs by severity" value={level} onChange={(event) => setLevel(event.target.value)}><option value="all">All levels</option>{[...new Set((query.data ?? []).map((item) => item.level))].map((item) => <option key={item}>{item}</option>)}</select></div>
      {entries.length ? <div className="overflow-x-auto"><table className="w-full min-w-[700px] text-left text-[11px]"><thead><tr className="border-b border-slate-100 text-[10px] uppercase tracking-wide text-slate-400"><th className="pb-3">Time</th><th className="pb-3">Level</th><th className="pb-3">Category</th><th className="pb-3">Event</th><th className="pb-3">Details</th></tr></thead><tbody className="divide-y divide-slate-100">{entries.map((entry) => <tr key={entry.id}><td className="py-3 pr-3 whitespace-nowrap text-slate-400">{new Date(entry.created_at).toLocaleString()}</td><td className="py-3 pr-3"><span className={`rounded-full px-2 py-1 text-[9px] font-semibold uppercase ${entry.level === "error" || entry.level === "warning" ? "bg-amber-50 text-amber-700" : "bg-slate-100 text-slate-500"}`}>{entry.level}</span></td><td className="py-3 pr-3 text-slate-500">{entry.category}</td><td className="py-3 pr-3 font-medium">{entry.message}</td><td className="max-w-[240px] truncate py-3 text-slate-400">{JSON.stringify(entry.details)}</td></tr>)}</tbody></table></div> : <EmptyState text={query.isLoading ? "Loading activity…" : "No log entries yet."} />}
    </Panel>
  </div>;
}
