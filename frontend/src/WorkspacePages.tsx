import { useEffect, useMemo, useRef, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Check,
  CirclePlus,
  Download,
  FileText,
  KeyRound,
  LoaderCircle,
  MapPin,
  Pencil,
  Plus,
  Search,
  ShieldCheck,
  Sparkles,
  Trash2,
  Upload,
} from "lucide-react";

import AccountConnections from "./AccountConnections";
import {
  decideTailoredResume,
  createQA,
  createSearchConfig,
  downloadResume,
  downloadTailoredResume,
  deleteQA,
  deleteResume,
  deleteSearchConfig,
  deleteSecret,
  getProfile,
  getJobs,
  getQABank,
  getResumes,
  getResumeContent,
  getTailoredResumes,
  getSettings,
  getSearchConfigs,
  getSecretStatuses,
  renameResume,
  saveProfile,
  saveQA,
  saveSearchConfig,
  saveSecret,
  saveSetting,
  saveResumeContent,
  parseResume,
  downloadAllData,
  deleteAllData,
  setPrimaryResume,
  testSecret,
  tailorJob,
  uploadResume,
  type Profile,
  type QAEntry,
  type QAInput,
  type Job,
  type Resume,
  type TailoredResume,
  type SearchConfig,
  type SearchConfigInput,
} from "./api";

type Page = "Profile" | "Q&A bank" | "Resumes" | "Search settings" | "Settings" | "Accounts" | "Tailoring";
const inputClass =
  "mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-[13px] outline-none transition placeholder:text-slate-400 focus:border-blue-400 focus:ring-4 focus:ring-blue-50";
const labelClass = "block text-[12px] font-semibold text-slate-600";

const emptyProfile: Profile = {
  full_name: "",
  email: "",
  phone: "",
  location: "",
  headline: "",
  summary: "",
  linkedin_url: "",
  portfolio_url: "",
  years_experience: null,
};

function PageHeader({ eyebrow, title, subtitle, action }: { eyebrow: string; title: string; subtitle: string; action?: React.ReactNode }) {
  return <div className="mb-6 flex flex-wrap items-end justify-between gap-4"><div><p className="mb-1.5 text-[10px] font-bold uppercase tracking-[0.15em] text-accent">{eyebrow}</p><h1 className="text-[26px] font-bold tracking-tight">{title}</h1><p className="mt-1.5 text-[12px] text-slate-500">{subtitle}</p></div>{action}</div>;
}

function Card({ children, className = "" }: { children: React.ReactNode; className?: string }) {
  return <section className={`rounded-xl border border-slate-200/80 bg-white p-5 shadow-card sm:p-6 ${className}`}>{children}</section>;
}

function Feedback({ error, success }: { error?: string; success?: string }) {
  if (!error && !success) return null;
  return <p role={error ? "alert" : "status"} className={`mt-4 rounded-lg px-3 py-2.5 text-[11px] ${error ? "bg-rose-50 text-rose-700" : "bg-emerald-50 text-emerald-700"}`}>{error ?? success}</p>;
}

function ProfilePage() {
  const client = useQueryClient();
  const profileQuery = useQuery({ queryKey: ["profile"], queryFn: getProfile });
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (profileQuery.data) setProfile({ ...emptyProfile, ...profileQuery.data });
  }, [profileQuery.data]);
  const save = useMutation({
    mutationFn: saveProfile,
    onSuccess: async (saved) => {
      setProfile({ ...emptyProfile, ...saved });
      setNotice("Your profile has been saved.");
      setError("");
      await client.invalidateQueries({ queryKey: ["profile"] });
    },
    onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not save your profile."),
  });
  const set = (key: keyof Profile, value: string | number | null) =>
    setProfile((current) => ({ ...current, [key]: value }));
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Your details" title="Profile" subtitle="Keep your contact details and professional story ready to use." />
    <Card>
      {profileQuery.isLoading ? <Loading /> : <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Full name" value={profile.full_name} onChange={(value) => set("full_name", value)} placeholder="Your name" />
        <Field label="Email address" type="email" value={profile.email} onChange={(value) => set("email", value)} placeholder="you@example.com" />
        <Field label="Phone" value={profile.phone} onChange={(value) => set("phone", value)} placeholder="Phone number" />
        <Field label="Location" value={profile.location} onChange={(value) => set("location", value)} placeholder="City, country" />
        <Field label="Professional headline" value={profile.headline} onChange={(value) => set("headline", value)} placeholder="Role · area of expertise" />
        <Field label="Years of experience" type="number" min="0" value={profile.years_experience?.toString() ?? ""} onChange={(value) => set("years_experience", value ? Number(value) : null)} placeholder="e.g. 5" />
        <Field label="LinkedIn profile" value={profile.linkedin_url} onChange={(value) => set("linkedin_url", value)} placeholder="https://linkedin.com/in/…" />
        <Field label="Portfolio or website" value={profile.portfolio_url} onChange={(value) => set("portfolio_url", value)} placeholder="https://…" />
        <label className={`${labelClass} sm:col-span-2`}>Professional summary<textarea className={inputClass} rows={5} value={profile.summary} onChange={(event) => set("summary", event.target.value)} placeholder="A few sentences about your experience, strengths, and goals." /></label>
      </div>}
      <Feedback error={error} success={notice} />
      <div className="mt-5 flex justify-end"><button type="button" disabled={save.isPending} onClick={() => save.mutate(profile)} className="rounded-lg bg-accent px-4 py-2.5 text-[11px] font-semibold text-white hover:bg-blue-700 disabled:opacity-50">{save.isPending ? "Saving…" : "Save profile"}</button></div>
    </Card>
  </div>;
}

function QABankPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["qa-bank"], queryFn: getQABank });
  const [editing, setEditing] = useState<number | "new" | null>(null);
  const [draft, setDraft] = useState<QAInput>(emptyQA());
  const [error, setError] = useState("");
  const importInput = useRef<HTMLInputElement>(null);
  const [importNotice, setImportNotice] = useState("");
  const save = useMutation({
    mutationFn: async () => editing === "new" ? createQA(draft) : saveQA(editing!, draft),
    onSuccess: async () => { setEditing(null); setError(""); await client.invalidateQueries({ queryKey: ["qa-bank"] }); },
    onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not save this answer."),
  });
  const remove = useMutation({ mutationFn: deleteQA, onSuccess: () => client.invalidateQueries({ queryKey: ["qa-bank"] }) });
  function edit(entry?: QAEntry) {
    setDraft(entry ? { question: entry.question, answer: entry.answer, category: entry.category, tags: entry.tags } : emptyQA());
    setEditing(entry?.id ?? "new");
    setError("");
  }
  async function importFile(file: File) {
    setImportNotice("");
    try {
      const parsed: unknown = JSON.parse(await file.text());
      const entries = Array.isArray(parsed)
        ? parsed
        : typeof parsed === "object" && parsed !== null && Array.isArray((parsed as { qa_bank?: unknown }).qa_bank)
          ? (parsed as { qa_bank: unknown[] }).qa_bank
          : null;
      if (!entries || entries.length > 500) throw new Error("Choose a Q&A JSON array with no more than 500 entries.");
      const normalized = entries.map((entry) => {
        if (typeof entry !== "object" || entry === null) throw new Error("Every Q&A entry must be an object.");
        const item = entry as Record<string, unknown>;
        if (typeof item.question !== "string" || !item.question.trim()) throw new Error("Every imported entry needs a question.");
        const tags = Array.isArray(item.tags) ? item.tags.filter((tag): tag is string => typeof tag === "string") : [];
        return {
          question: item.question.trim(),
          answer: typeof item.answer === "string" ? item.answer : "",
          category: typeof item.category === "string" ? item.category : "general",
          tags,
        };
      });
      for (const entry of normalized) await createQA(entry);
      await client.invalidateQueries({ queryKey: ["qa-bank"] });
      setImportNotice(`Imported ${normalized.length} answer${normalized.length === 1 ? "" : "s"}.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Could not import this Q&A file.");
    }
  }
  function exportEntries() {
    const blob = new Blob([JSON.stringify(query.data ?? [], null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = "applypilot-qa-bank.json";
    link.click();
    URL.revokeObjectURL(url);
  }
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Your personal library" title="Q&A bank" subtitle="Reuse thoughtful answers to common application questions." action={<div className="flex flex-wrap gap-2"><button type="button" onClick={exportEntries} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"><Download size={13} /> Export</button><button type="button" onClick={() => importInput.current?.click()} className="inline-flex items-center gap-2 rounded-lg border border-slate-200 px-3 py-2.5 text-[11px] font-semibold text-slate-600 hover:bg-slate-50"><Upload size={13} /> Import</button><input ref={importInput} type="file" accept="application/json,.json" className="sr-only" onChange={(event) => { const file = event.target.files?.[0]; if (file) void importFile(file); event.target.value = ""; }} /><button type="button" onClick={() => edit()} className="inline-flex items-center gap-2 rounded-lg bg-accent px-3.5 py-2.5 text-[11px] font-semibold text-white hover:bg-blue-700"><Plus size={14} /> Add answer</button></div>} />
    {importNotice && <Feedback success={importNotice} />}
    {editing !== null && <Card className="mb-4 border-blue-100">
      <h2 className="text-[13px] font-bold">{editing === "new" ? "Add a question and answer" : "Edit answer"}</h2>
      <div className="mt-4 grid gap-3 sm:grid-cols-2">
        <label className={`${labelClass} sm:col-span-2`}>Question<input className={inputClass} value={draft.question} onChange={(event) => setDraft({ ...draft, question: event.target.value })} /></label>
        <label className={`${labelClass} sm:col-span-2`}>Your answer<textarea className={inputClass} rows={4} value={draft.answer} onChange={(event) => setDraft({ ...draft, answer: event.target.value })} /></label>
        <Field label="Category" value={draft.category} onChange={(value) => setDraft({ ...draft, category: value })} placeholder="general" />
        <Field label="Tags (comma separated)" value={draft.tags.join(", ")} onChange={(value) => setDraft({ ...draft, tags: value.split(",").map((tag) => tag.trim()).filter(Boolean) })} placeholder="leadership, teamwork" />
      </div>
      <Feedback error={error} />
      <div className="mt-4 flex justify-end gap-2"><button type="button" onClick={() => setEditing(null)} className="rounded-lg px-3 py-2 text-[11px] font-semibold text-slate-500 hover:bg-slate-50">Cancel</button><button type="button" disabled={save.isPending || !draft.question.trim()} onClick={() => save.mutate()} className="rounded-lg bg-accent px-4 py-2 text-[11px] font-semibold text-white disabled:opacity-40">{save.isPending ? "Saving…" : "Save answer"}</button></div>
    </Card>}
    {query.isLoading ? <Loading /> : (query.data ?? []).length ? <div className="space-y-3">{query.data?.map((entry) => <Card key={entry.id} className="p-4 sm:p-5">
      <div className="flex items-start justify-between gap-4"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h2 className="text-[13px] font-bold">{entry.question}</h2><span className="rounded-full bg-blue-50 px-2 py-0.5 text-[9px] font-semibold capitalize text-accent">{entry.category}</span></div><p className="mt-2 whitespace-pre-line text-[12px] leading-relaxed text-slate-500">{entry.answer || <span className="italic text-slate-400">No answer added yet.</span>}</p>{entry.tags.length > 0 && <div className="mt-3 flex flex-wrap gap-1.5">{entry.tags.map((tag) => <span key={tag} className="rounded-full bg-slate-100 px-2 py-1 text-[9px] text-slate-500">{tag}</span>)}</div>}</div><div className="flex shrink-0 gap-1"><IconButton label="Edit answer" onClick={() => edit(entry)}><Pencil size={14} /></IconButton><IconButton label="Delete answer" onClick={() => remove.mutate(entry.id)}><Trash2 size={14} /></IconButton></div></div>
    </Card>)}</div> : <Empty icon={<Check size={18} />} title="Your answer bank is ready" detail="Add a question to create your first reusable answer." />}
  </div>;
}

function ResumesPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["resumes"], queryFn: getResumes });
  const [error, setError] = useState("");
  const [editingResume, setEditingResume] = useState<number | null>(null);
  const upload = useMutation({ mutationFn: uploadResume, onSuccess: () => { setError(""); void client.invalidateQueries({ queryKey: ["resumes"] }); }, onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not upload the resume.") });
  const primary = useMutation({ mutationFn: setPrimaryResume, onSuccess: () => client.invalidateQueries({ queryKey: ["resumes"] }) });
  const remove = useMutation({ mutationFn: deleteResume, onSuccess: () => client.invalidateQueries({ queryKey: ["resumes"] }) });
  const rename = useMutation({ mutationFn: ({ id, title }: { id: number; title: string }) => renameResume(id, title), onSuccess: () => client.invalidateQueries({ queryKey: ["resumes"] }) });
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Your documents" title="Resumes" subtitle="Manage your base resume and review approved tailored versions." action={<label className={`inline-flex cursor-pointer items-center gap-2 rounded-lg bg-accent px-3.5 py-2.5 text-[11px] font-semibold text-white hover:bg-blue-700 ${upload.isPending ? "opacity-50" : ""}`}><input type="file" accept=".pdf,.doc,.docx,.rtf" className="sr-only" disabled={upload.isPending} onChange={(event) => { const file = event.target.files?.[0]; if (file) upload.mutate(file); event.target.value = ""; }} />{upload.isPending ? <LoaderCircle size={14} className="animate-spin" /> : <CirclePlus size={14} />} Upload resume</label>} />
    <Feedback error={error} success={upload.isSuccess ? "Resume uploaded. It is stored on this device." : undefined} />
    {query.isLoading ? <Loading /> : (query.data ?? []).length ? <div className="mt-4 space-y-3">{query.data?.map((resume) => <div key={resume.id}><ResumeRow resume={resume} onPrimary={() => primary.mutate(resume.id)} onDelete={() => remove.mutate(resume.id)} onRename={(title) => rename.mutate({ id: resume.id, title })} onEdit={() => setEditingResume(editingResume === resume.id ? null : resume.id)} />{editingResume === resume.id && <ResumeEditor resumeId={resume.id} canParse={resume.mime_type === "application/pdf"} onSaved={() => client.invalidateQueries({ queryKey: ["resumes"] })} />}</div>)}</div> : <Empty icon={<FileText size={18} />} title="No resumes uploaded yet" detail="Upload a PDF, Word, or RTF resume, up to 20 MB." />}
    <p className="mt-4 text-[10px] text-slate-400">Resume files stay on this device. Parsing is an explicit action and requires a configured AI provider.</p>
  </div>;
}

function ResumeRow({ resume, onPrimary, onDelete, onRename, onEdit }: { resume: Resume; onPrimary: () => void; onDelete: () => void; onRename: (title: string) => void; onEdit: () => void }) {
  const [title, setTitle] = useState(resume.title);
  const [editing, setEditing] = useState(false);
  return <Card className="p-4 sm:p-5"><div className="flex flex-wrap items-center justify-between gap-4"><div className="flex min-w-0 items-center gap-3"><span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-blue-50 text-accent"><FileText size={18} /></span><div className="min-w-0">{editing ? <div className="flex gap-2"><input aria-label="Resume title" className="rounded border border-slate-200 px-2 py-1 text-[12px]" value={title} onChange={(event) => setTitle(event.target.value)} /><button type="button" aria-label="Save resume title" onClick={() => { onRename(title); setEditing(false); }} className="text-emerald-600"><Check size={15} /></button></div> : <p className="truncate text-[12px] font-semibold">{resume.title}</p>}<p className="mt-1 truncate text-[10px] text-slate-400">{resume.original_filename} · Added {new Date(resume.created_at).toLocaleDateString()}</p></div></div><div className="flex flex-wrap items-center gap-2">{resume.is_primary ? <span className="rounded-full bg-emerald-50 px-2.5 py-1 text-[9px] font-semibold text-emerald-700">Primary resume</span> : <button type="button" onClick={onPrimary} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-[10px] font-semibold text-slate-600 hover:bg-slate-50">Make primary</button>}<button type="button" onClick={onEdit} className="rounded-md border border-slate-200 px-2.5 py-1.5 text-[10px] font-semibold text-slate-600 hover:bg-slate-50">Base editor</button><IconButton label="Download resume" onClick={() => void downloadResume(resume.id, resume.original_filename)}><Download size={14} /></IconButton><IconButton label="Rename resume" onClick={() => setEditing(true)}><Pencil size={14} /></IconButton><IconButton label="Delete resume" onClick={onDelete}><Trash2 size={14} /></IconButton></div></div></Card>;
}

function ResumeEditor({ resumeId, canParse, onSaved }: { resumeId: number; canParse: boolean; onSaved: () => void }) {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["resume-content", resumeId], queryFn: () => getResumeContent(resumeId) });
  const [draft, setDraft] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  useEffect(() => {
    if (query.data) setDraft(JSON.stringify(query.data.parsed_data, null, 2));
  }, [query.data]);
  const parse = useMutation({
    mutationFn: () => parseResume(resumeId),
    onSuccess: async (result) => {
      setDraft(JSON.stringify(result.parsed_data, null, 2));
      setError("");
      setMessage("Resume parsed. Review the structured data before saving.");
      await client.invalidateQueries({ queryKey: ["resume-content", resumeId] });
      setDraft(JSON.stringify(result.parsed_data, null, 2));
    },
    onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not parse this resume."),
  });
  const save = useMutation({
    mutationFn: () => {
      const parsed: unknown = JSON.parse(draft);
      if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) throw new Error("Resume data must be a JSON object.");
      return saveResumeContent(resumeId, parsed as Record<string, unknown>);
    },
    onSuccess: async () => {
      setError("");
      setMessage("Base resume content saved.");
      await client.invalidateQueries({ queryKey: ["resume-content", resumeId] });
      onSaved();
    },
    onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not save the resume content."),
  });
  return <Card className="mt-2 border-blue-100 bg-blue-50/30">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><h3 className="text-[12px] font-bold">Base resume editor</h3><p className="mt-1 text-[10px] leading-relaxed text-slate-500">{canParse ? "Parse a PDF with your configured AI provider, then edit the structured facts used for tailoring." : "Structured resume data can be edited here; automatic parsing currently supports PDF files."}</p></div><button type="button" disabled={!canParse || parse.isPending} onClick={() => parse.mutate()} className="rounded-lg border border-slate-200 bg-white px-3 py-2 text-[10px] font-semibold text-slate-600 disabled:opacity-50">{parse.isPending ? "Parsing…" : query.data?.parsed_data && Object.keys(query.data.parsed_data).length ? "Re-parse PDF" : "Parse PDF"}</button></div>
    {query.isLoading ? <Loading /> : <textarea aria-label="Structured resume JSON" className={`${inputClass} mt-3 font-mono text-[10px] leading-relaxed`} rows={16} value={draft} onChange={(event) => setDraft(event.target.value)} placeholder="Parse a PDF to populate your structured resume." />}
    {query.data?.content_text && <details className="mt-2"><summary className="cursor-pointer text-[10px] font-semibold text-slate-500">Extracted source text</summary><pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap rounded-lg bg-white p-3 text-[9px] leading-relaxed text-slate-500">{query.data.content_text}</pre></details>}
    {error && <Feedback error={error} />}{message && <Feedback success={message} />}
    <div className="mt-3 flex justify-end"><button type="button" disabled={save.isPending || !draft.trim()} onClick={() => save.mutate()} className="rounded-lg bg-accent px-3.5 py-2 text-[10px] font-semibold text-white disabled:opacity-50">{save.isPending ? "Saving…" : "Save base resume"}</button></div>
  </Card>;
}

const emptySearch: SearchConfigInput = { name: "My job search", enabled: false, platform: "linkedin", keywords: [], locations: [], job_titles: [], filters: {} };

function SearchSettingsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["search-configs"], queryFn: getSearchConfigs });
  const [draft, setDraft] = useState<SearchConfigInput>(emptySearch);
  const [editing, setEditing] = useState<number | null>(null);
  const [error, setError] = useState("");
  const [success, setSuccess] = useState("");
  const save = useMutation({
    mutationFn: () => editing === null ? createSearchConfig(draft) : saveSearchConfig(editing, draft),
    onSuccess: async () => { setDraft(emptySearch); setEditing(null); setError(""); setSuccess("Search preferences saved."); await client.invalidateQueries({ queryKey: ["search-configs"] }); },
    onError: (reason) => setError(reason instanceof Error ? reason.message : "Could not save search preferences."),
  });
  const remove = useMutation({ mutationFn: deleteSearchConfig, onSuccess: () => client.invalidateQueries({ queryKey: ["search-configs"] }) });
  function edit(item: SearchConfig) {
    setDraft({ name: item.name, enabled: item.enabled, platform: item.platform, keywords: item.keywords, locations: item.locations, job_titles: item.job_titles, filters: item.filters });
    setEditing(item.id);
    setSuccess("");
  }
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Plan your next move" title="Search settings" subtitle="Choose platforms and filters for searches. Enable a saved search to start it from Jobs." action={<button type="button" onClick={() => { setDraft(emptySearch); setEditing(null); }} className="inline-flex items-center gap-2 rounded-lg bg-accent px-3.5 py-2.5 text-[11px] font-semibold text-white hover:bg-blue-700"><Plus size={14} /> New search</button>} />
    <Card className="mb-5">
      <div className="mb-4 flex items-start gap-2.5"><span className="grid h-8 w-8 place-items-center rounded-lg bg-blue-50 text-accent"><Search size={16} /></span><div><h2 className="text-[13px] font-bold">{editing === null ? "Search preferences" : "Edit search preferences"}</h2><p className="mt-1 text-[10px] text-slate-400">Run enabled configurations from the Jobs page. Applications always pause for human approval before submission.</p></div></div>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Search name" value={draft.name} onChange={(value) => setDraft({ ...draft, name: value })} />
        <label className={labelClass}>Job platform<select className={inputClass} value={draft.platform} onChange={(event) => setDraft({ ...draft, platform: event.target.value })}>{draft.platform === "manual" && <option value="manual" disabled>Choose a platform</option>}<option value="linkedin">LinkedIn</option><option value="indeed">Indeed</option><option value="glassdoor">Glassdoor</option><option value="reed">Reed</option><option value="topjobs_lk">TopJobs.lk</option><option value="generic">Generic job board</option></select></label>
        <Field label="Keywords (comma separated)" value={draft.keywords.join(", ")} onChange={(value) => setDraft({ ...draft, keywords: splitList(value) })} placeholder="Product designer, UX research" />
        <Field label="Locations (comma separated)" value={draft.locations.join(", ")} onChange={(value) => setDraft({ ...draft, locations: splitList(value) })} placeholder="Remote, New York" />
        <Field label="Job titles (comma separated)" value={draft.job_titles.join(", ")} onChange={(value) => setDraft({ ...draft, job_titles: splitList(value) })} placeholder="Senior designer, UX lead" />
        {draft.platform === "generic" && <Field label="Generic board search URL" value={String(draft.filters.board_url ?? "")} onChange={(value) => setDraft({ ...draft, filters: { ...draft.filters, board_url: value } })} placeholder="https://jobs.example/search" />}
        <label className={labelClass}>Job type<select className={inputClass} value={String(draft.filters.job_type ?? "")} onChange={(event) => setDraft({ ...draft, filters: { ...draft.filters, job_type: event.target.value } })}><option value="">Any type</option><option value="full-time">Full time</option><option value="part-time">Part time</option><option value="contract">Contract</option><option value="internship">Internship</option></select></label>
        <label className={labelClass}>Posted within<select className={inputClass} value={String(draft.filters.date_posted ?? "")} onChange={(event) => setDraft({ ...draft, filters: { ...draft.filters, date_posted: event.target.value } })}><option value="">Any time</option><option value="day">Past day</option><option value="week">Past week</option><option value="month">Past month</option></select></label>
        <label className="flex items-center gap-2 self-center text-[11px] font-medium text-slate-600"><input type="checkbox" checked={draft.enabled} onChange={(event) => setDraft({ ...draft, enabled: event.target.checked })} className="h-4 w-4 rounded border-slate-300 text-accent focus:ring-accent" />Mark as an active preference</label>
      </div>
      <Feedback error={error} success={success} />
      <div className="mt-5 flex justify-end gap-2">{editing !== null && <button type="button" onClick={() => { setEditing(null); setDraft(emptySearch); }} className="rounded-lg px-3 py-2 text-[11px] font-semibold text-slate-500">Cancel</button>}<button type="button" disabled={save.isPending || !draft.name.trim()} onClick={() => save.mutate()} className="rounded-lg bg-accent px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-40">{save.isPending ? "Saving…" : "Save search"}</button></div>
    </Card>
    <h2 className="mb-3 text-[12px] font-bold">Saved searches <span className="font-medium text-slate-400">({query.data?.length ?? 0})</span></h2>
    {query.isLoading ? <Loading /> : (query.data ?? []).length ? <div className="space-y-3">{query.data?.map((item) => <SearchRow key={item.id} item={item} onEdit={() => edit(item)} onDelete={() => remove.mutate(item.id)} />)}</div> : <Empty icon={<Search size={18} />} title="No saved searches" detail="Create a search above to save your first set of preferences." />}
  </div>;
}

function SearchRow({ item, onEdit, onDelete }: { item: SearchConfig; onEdit: () => void; onDelete: () => void }) {
  const details = useMemo(() => [...item.keywords, ...item.locations].slice(0, 5), [item.keywords, item.locations]);
  return <Card className="p-4 sm:p-5"><div className="flex flex-wrap items-center justify-between gap-3"><div className="min-w-0"><div className="flex flex-wrap items-center gap-2"><h3 className="text-[12px] font-bold">{item.name}</h3><span className={`rounded-full px-2 py-0.5 text-[9px] font-semibold ${item.enabled ? "bg-emerald-50 text-emerald-700" : "bg-slate-100 text-slate-500"}`}>{item.enabled ? "Active preference" : "Draft"}</span><span className="rounded-full bg-blue-50 px-2 py-0.5 text-[9px] font-semibold capitalize text-accent">{item.platform.replaceAll("_", " ")}</span></div><div className="mt-2 flex flex-wrap gap-x-3 gap-y-1">{details.map((part) => <span key={part} className="inline-flex items-center gap-1 text-[10px] text-slate-400">{item.locations.includes(part) ? <MapPin size={11} /> : <Search size={10} />}{part}</span>)}</div></div><div className="flex gap-1"><IconButton label="Edit search" onClick={onEdit}><Pencil size={14} /></IconButton><IconButton label="Delete search" onClick={onDelete}><Trash2 size={14} /></IconButton></div></div></Card>;
}

function SettingsPage() {
  const client = useQueryClient();
  const query = useQuery({ queryKey: ["secrets"], queryFn: getSecretStatuses });
  const settingsQuery = useQuery({ queryKey: ["settings"], queryFn: getSettings });
  const [values, setValues] = useState<Record<string, string>>({});
  const [feedback, setFeedback] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [timeoutDraft, setTimeoutDraft] = useState("300");
  const [deletePhrase, setDeletePhrase] = useState("");
  const timeoutSetting = settingsQuery.data?.find((setting) => setting.key === "pending_action_timeout_seconds");
  const tailorMode = settingsQuery.data?.find((setting) => setting.key === "tailor_mode")?.value;
  const coverLetterSetting = settingsQuery.data?.find((setting) => setting.key === "generate_cover_letter")?.value;
  const themeSetting = settingsQuery.data?.find((setting) => setting.key === "theme")?.value;
  useEffect(() => {
    const value = timeoutSetting?.value;
    if (typeof value === "number") setTimeoutDraft(String(value));
  }, [timeoutSetting?.value]);
  const saveTimeout = useMutation({
    mutationFn: () => saveSetting("pending_action_timeout_seconds", Number(timeoutDraft)),
    onSuccess: () => {
      void client.invalidateQueries({ queryKey: ["settings"] });
      setFeedback((current) => ({ ...current, pending_action_timeout_seconds: "Timeout preference saved." }));
    },
    onError: (reason) => setFeedback((current) => ({
      ...current,
      pending_action_timeout_seconds: reason instanceof Error ? reason.message : "Could not save the timeout preference.",
    })),
  });
  const clearWorkspace = useMutation({
    mutationFn: deleteAllData,
    onSuccess: async () => {
      setDeletePhrase("");
      setFeedback((current) => ({ ...current, delete_all: "Workspace data, local resume files, browser sessions, and saved credentials were deleted." }));
      await client.invalidateQueries();
    },
    onError: (reason) => setFeedback((current) => ({
      ...current,
      delete_all: reason instanceof Error ? reason.message : "Could not delete workspace data.",
    })),
  });
  const apiProviders = [{ key: "groq", title: "Groq", note: "Primary AI provider" }, { key: "gemini", title: "Google AI", note: "Gemini fallback" }, { key: "openai", title: "OpenAI", note: "Legacy model access key" }, { key: "anthropic", title: "Anthropic", note: "Legacy Claude API key" }];
  const isSaved = (key: string) => query.data?.some((secret) => secret.name === key && secret.configured) ?? false;
  async function run(key: string, test: boolean) {
    setBusy(key);
    setFeedback((current) => ({ ...current, [key]: "" }));
    try {
      if (values[key]?.trim()) {
        await saveSecret(key, values[key].trim());
        setValues((current) => ({ ...current, [key]: "" }));
        await client.invalidateQueries({ queryKey: ["secrets"] });
      }
      if (test) {
        const result = await testSecret(key);
        setFeedback((current) => ({ ...current, [key]: result.message }));
      } else setFeedback((current) => ({ ...current, [key]: "Password saved securely." }));
    } catch (reason) {
      setFeedback((current) => ({ ...current, [key]: reason instanceof Error ? reason.message : "Could not save this credential." }));
    } finally { setBusy(null); }
  }
  async function remove(key: string) {
    setBusy(key);
    try { await deleteSecret(key); await client.invalidateQueries({ queryKey: ["secrets"] }); setFeedback((current) => ({ ...current, [key]: "Credential removed." })); }
    catch (reason) { setFeedback((current) => ({ ...current, [key]: reason instanceof Error ? reason.message : "Could not remove this credential." })); }
    finally { setBusy(null); }
  }
  return <div className="mx-auto max-w-[1000px]">
  <PageHeader eyebrow="Personalize your workspace" title="Settings" subtitle="Manage appearance, data, review timing, and credentials stored in your operating system’s credential manager." />
  <Card className="mb-4">
    <div className="mb-2 flex items-center gap-2"><Sparkles size={16} className="text-accent" /><h2 className="text-[13px] font-bold">Appearance</h2></div>
    <label className="block max-w-sm text-[11px] font-semibold text-slate-600">Color theme
      <select className={inputClass} value={themeSetting === "dark" ? "dark" : "light"} onChange={async (event) => {
        try {
          await saveSetting("theme", event.target.value);
          await client.invalidateQueries({ queryKey: ["settings"] });
          setFeedback((current) => ({ ...current, theme: "Theme preference saved." }));
        } catch (reason) {
          setFeedback((current) => ({ ...current, theme: reason instanceof Error ? reason.message : "Could not save theme." }));
        }
      }}>
        <option value="light">Light</option><option value="dark">Dark</option>
      </select>
    </label>
    {feedback.theme && <p className="mt-2 text-[10px] text-slate-500">{feedback.theme}</p>}
  </Card>
  <Card className="mb-4">
    <div className="mb-2 flex items-center gap-2"><Download size={16} className="text-accent" /><h2 className="text-[13px] font-bold">Workspace data</h2></div>
    <p className="mb-4 text-[11px] leading-relaxed text-slate-500">Export jobs, applications, answers, settings, logs, screenshots, and uploaded resume files as a JSON backup. OS credentials and browser sessions are not included in exports.</p>
    <button type="button" onClick={() => void downloadAllData().then(() => setFeedback((current) => ({ ...current, export_all: "Workspace backup downloaded." }))).catch((reason) => setFeedback((current) => ({ ...current, export_all: reason instanceof Error ? reason.message : "Could not export workspace data." })))} className="rounded-lg border border-slate-200 px-3.5 py-2.5 text-[11px] font-semibold text-slate-600 hover:bg-slate-50">Export all data</button>
    {feedback.export_all && <p role="status" className="mt-2 text-[10px] text-slate-500">{feedback.export_all}</p>}
  </Card>
    <div className="mb-4 flex items-start gap-3 rounded-xl border border-emerald-100 bg-emerald-50/70 p-4"><ShieldCheck size={18} className="mt-0.5 text-emerald-600" /><p className="text-[11px] leading-relaxed text-emerald-800"><strong>Secrets are not stored in the database or files.</strong> ApplyPilot uses the system keyring (Windows Credential Manager on Windows). Without an available secure keyring, credentials cannot be saved.</p></div>
  <Card className="mb-4">
    <div className="mb-2 flex items-center gap-2"><KeyRound size={16} className="text-accent" /><h2 className="text-[13px] font-bold">Pending action timeout</h2></div>
    <p className="mb-3 text-[11px] leading-relaxed text-slate-500">How long a review modal waits before safely skipping an unanswered action. Set to 0 to disable the timer.</p>
    <div className="flex flex-wrap items-end gap-2">
      <label className="min-w-[180px] flex-1 text-[11px] font-semibold text-slate-600">
        Timeout in seconds
        <input
          aria-label="Pending action timeout in seconds"
          className={inputClass}
          type="number"
          min="0"
          max="86400"
          step="30"
          value={timeoutDraft}
          onChange={(event) => setTimeoutDraft(event.target.value)}
        />
      </label>
      <button
        type="button"
        disabled={saveTimeout.isPending || !/^\d+$/.test(timeoutDraft) || Number(timeoutDraft) > 86400}
        onClick={() => saveTimeout.mutate()}
        className="rounded-lg bg-accent px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-40"
      >
        {saveTimeout.isPending ? "Saving…" : "Save timeout"}
      </button>
    </div>
    {feedback.pending_action_timeout_seconds && <p className="mt-2 text-[10px] text-slate-500">{feedback.pending_action_timeout_seconds}</p>}
  </Card>
  <Card className="mb-4">
    <div className="mb-2 flex items-center gap-2"><FileText size={16} className="text-accent" /><h2 className="text-[13px] font-bold">Per-job resume tailoring</h2></div>
    <p className="mb-4 text-[11px] leading-relaxed text-slate-500">Tailoring only reorders or rephrases facts from your parsed base resume. Every generated document is checked for unsupported claims.</p>
    <label className="block max-w-md text-[11px] font-semibold text-slate-600">Tailoring mode
      <select
        aria-label="Resume tailoring mode"
        className={inputClass}
        value={typeof tailorMode === "string" ? tailorMode : "never"}
        onChange={async (event) => {
          try {
            await saveSetting("tailor_mode", event.target.value);
            await client.invalidateQueries({ queryKey: ["settings"] });
            setFeedback((current) => ({ ...current, tailor_mode: "Tailoring mode saved." }));
          } catch (reason) {
            setFeedback((current) => ({ ...current, tailor_mode: reason instanceof Error ? reason.message : "Could not save tailoring mode." }));
          }
        }}
      >
        <option value="auto">Auto-tailor and use validated resumes</option>
        <option value="tailor-and-ask">Tailor and ask for approval</option>
        <option value="never">Never tailor; use the base resume</option>
      </select>
    </label>
    <label className="mt-4 flex items-start gap-2 text-[11px] leading-relaxed text-slate-600">
      <input
        type="checkbox"
        checked={coverLetterSetting === true}
        onChange={async (event) => {
          try {
            await saveSetting("generate_cover_letter", event.target.checked);
            await client.invalidateQueries({ queryKey: ["settings"] });
            setFeedback((current) => ({ ...current, generate_cover_letter: "Cover-letter preference saved." }));
          } catch (reason) {
            setFeedback((current) => ({ ...current, generate_cover_letter: reason instanceof Error ? reason.message : "Could not save cover-letter preference." }));
          }
        }}
      />
      Generate an optional validated cover letter during automatic tailoring
    </label>
    {(feedback.tailor_mode || feedback.generate_cover_letter) && <p className="mt-2 text-[10px] text-slate-500">{feedback.tailor_mode || feedback.generate_cover_letter}</p>}
  </Card>
    <Card className="mb-4">
      <div className="mb-4 flex items-center gap-2"><KeyRound size={16} className="text-accent" /><h2 className="text-[13px] font-bold">AI provider keys</h2></div>
      <div className="space-y-4">{apiProviders.map(({ key, title, note }) => <div key={key} className="rounded-lg border border-slate-100 p-4">
        <div className="flex flex-wrap items-center justify-between gap-2"><div><p className="text-[12px] font-semibold">{title}</p><p className="mt-0.5 text-[10px] text-slate-400">{isSaved(key) ? "Key stored securely" : note}</p></div>{isSaved(key) && <span className="inline-flex items-center gap-1 text-[10px] font-semibold text-emerald-600"><Check size={13} /> Connected</span>}</div>
        <div className="mt-3 flex flex-wrap gap-2"><input type="password" autoComplete="new-password" className={`${inputClass} mt-0 min-w-[200px] flex-1`} value={values[key] ?? ""} onChange={(event) => setValues({ ...values, [key]: event.target.value })} placeholder={isSaved(key) ? "Enter a new key to replace" : "Paste your API key"} /><button type="button" disabled={busy !== null || (!values[key]?.trim() && !isSaved(key))} onClick={() => void run(key, true)} className="rounded-lg border border-slate-200 px-3 py-2 text-[10px] font-semibold text-slate-600 disabled:opacity-40">{busy === key ? "Checking…" : values[key]?.trim() ? "Save & test" : "Test key"}</button>{isSaved(key) && <button type="button" disabled={busy !== null} onClick={() => void remove(key)} className="rounded-lg px-3 py-2 text-[10px] font-semibold text-rose-600 hover:bg-rose-50">Remove</button>}</div>
        {feedback[key] && <p className="mt-2 text-[10px] text-slate-500">{feedback[key]}</p>}
      </div>)}</div>
    </Card>
    <Card>
      <div className="mb-3 flex items-center gap-2"><KeyRound size={16} className="text-accent" /><h2 className="text-[13px] font-bold">Gmail app password</h2><span className="rounded-full bg-slate-100 px-2 py-0.5 text-[9px] font-semibold text-slate-500">Optional</span></div>
      <p className="mb-4 text-[11px] leading-relaxed text-slate-500">Use an app password created in Google Account settings, not your regular account password. Email integration is not active yet.</p>
      <div className="flex flex-wrap gap-2"><input type="password" autoComplete="new-password" className={`${inputClass} mt-0 min-w-[200px] flex-1`} value={values.gmail_app_password ?? ""} onChange={(event) => setValues({ ...values, gmail_app_password: event.target.value })} placeholder={isSaved("gmail_app_password") ? "Password stored securely" : "App password"} /><button type="button" disabled={busy !== null || !values.gmail_app_password?.trim()} onClick={() => void run("gmail_app_password", false)} className="rounded-lg bg-accent px-3 py-2 text-[10px] font-semibold text-white disabled:opacity-40">Save securely</button>{isSaved("gmail_app_password") && <button type="button" disabled={busy !== null} onClick={() => void remove("gmail_app_password")} className="rounded-lg px-3 py-2 text-[10px] font-semibold text-rose-600 hover:bg-rose-50">Remove</button>}</div>
      {feedback.gmail_app_password && <p className="mt-2 text-[10px] text-slate-500">{feedback.gmail_app_password}</p>}
    </Card>
    <Card className="mt-4 border-rose-200">
      <div className="mb-2 flex items-center gap-2"><Trash2 size={16} className="text-rose-600" /><h2 className="text-[13px] font-bold text-rose-700">Delete all data</h2></div>
      <p className="mb-3 text-[11px] leading-relaxed text-slate-500">This permanently removes your workspace records, uploaded resumes, generated files, browser sessions, and stored OS credentials. Export a backup first; this action cannot be undone.</p>
      <div className="flex flex-wrap gap-2">
        <input aria-label="Type DELETE to confirm" className={`${inputClass} mt-0 min-w-[160px] flex-1`} value={deletePhrase} onChange={(event) => setDeletePhrase(event.target.value)} placeholder='Type "DELETE" to confirm' />
        <button type="button" disabled={deletePhrase !== "DELETE" || clearWorkspace.isPending} onClick={() => { if (window.confirm("Delete all ApplyPilot workspace data? This cannot be undone.")) clearWorkspace.mutate(); }} className="rounded-lg bg-rose-600 px-3.5 py-2.5 text-[11px] font-semibold text-white hover:bg-rose-700 disabled:cursor-not-allowed disabled:opacity-40">{clearWorkspace.isPending ? "Deleting…" : "Delete everything"}</button>
      </div>
      {feedback.delete_all && <p role="status" className="mt-2 text-[10px] text-slate-500">{feedback.delete_all}</p>}
    </Card>
  </div>;
}

export default function WorkspacePage({ page }: { page: Page }) {
  if (page === "Tailoring") return <TailoringPage />;
  if (page === "Accounts") return <AccountsPage />;
  if (page === "Profile") return <ProfilePage />;
  if (page === "Q&A bank") return <QABankPage />;
  if (page === "Resumes") return <ResumesPage />;
  if (page === "Search settings") return <SearchSettingsPage />;
  return <SettingsPage />;
}

function TailoringPage() {
  const client = useQueryClient();
  const jobsQuery = useQuery({ queryKey: ["jobs"], queryFn: getJobs });
  const resumesQuery = useQuery({ queryKey: ["resumes"], queryFn: getResumes });
  const recordsQuery = useQuery({ queryKey: ["tailored-resumes"], queryFn: getTailoredResumes });
  const [jobId, setJobId] = useState("");
  const [resumeId, setResumeId] = useState("");
  const [includeLetter, setIncludeLetter] = useState(false);
  const [feedback, setFeedback] = useState("");
  const generate = useMutation({
    mutationFn: () => tailorJob(Number(jobId), {
      ...(resumeId ? { resume_id: Number(resumeId) } : {}),
      generate_cover_letter: includeLetter,
    }),
    onSuccess: async () => {
      setFeedback("Tailored resume generated. Review its changes before use.");
      await client.invalidateQueries({ queryKey: ["tailored-resumes"] });
    },
    onError: (reason) => setFeedback(reason instanceof Error ? reason.message : "Could not tailor this resume."),
  });
  const decide = useMutation({
    mutationFn: ({ id, decision }: { id: number; decision: "approve" | "reject" }) => decideTailoredResume(id, decision),
    onSuccess: async () => {
      setFeedback("Review decision saved.");
      await Promise.all([
        client.invalidateQueries({ queryKey: ["tailored-resumes"] }),
        client.invalidateQueries({ queryKey: ["pending-actions"] }),
        client.invalidateQueries({ queryKey: ["status"] }),
      ]);
    },
    onError: (reason) => setFeedback(reason instanceof Error ? reason.message : "Could not save the review decision."),
  });
  const jobs = jobsQuery.data ?? [];
  const resumes = resumesQuery.data ?? [];
  const records = recordsQuery.data ?? [];
  const selectedJob = jobs.find((job) => String(job.id) === jobId);
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Application documents" title="Resume tailoring" subtitle="Generate a job-specific resume and compare every changed section before approval." />
    <Card className="mb-5">
      <div className="grid gap-4 sm:grid-cols-2">
        <label className={labelClass}>Job
          <select className={inputClass} value={jobId} onChange={(event) => setJobId(event.target.value)}>
            <option value="">Choose a job</option>
            {jobs.map((job) => <option key={job.id} value={job.id}>{job.title} · {job.company}</option>)}
          </select>
        </label>
        <label className={labelClass}>Base resume
          <select className={inputClass} value={resumeId} onChange={(event) => setResumeId(event.target.value)}>
            <option value="">Use primary resume</option>
            {resumes.map((resume) => <option key={resume.id} value={resume.id}>{resume.title}{resume.is_primary ? " · primary" : ""}</option>)}
          </select>
        </label>
      </div>
      <label className="mt-4 flex items-center gap-2 text-[11px] text-slate-600">
        <input type="checkbox" checked={includeLetter} onChange={(event) => setIncludeLetter(event.target.checked)} />
        Also generate a cover letter using verified resume facts
      </label>
      <button type="button" disabled={!selectedJob || resumes.length === 0 || generate.isPending} onClick={() => generate.mutate()} className="mt-4 rounded-lg bg-accent px-4 py-2.5 text-[11px] font-semibold text-white disabled:opacity-50">
        {generate.isPending ? "Generating…" : "Generate tailored resume"}
      </button>
      {feedback && <p role="status" className="mt-3 text-[11px] text-slate-500">{feedback}</p>}
    </Card>
    {recordsQuery.isLoading ? <Loading /> : records.length === 0 ? <Empty icon={<FileText size={18} />} title="No tailored resumes yet" detail="Choose a job and generate a document to review it here." /> : <div className="space-y-4">
      {records.map((record) => <TailoredResumeCard key={record.id} record={record} job={jobs.find((job) => job.id === record.job_id)} busy={decide.isPending} onDecision={(decision) => decide.mutate({ id: record.id, decision })} onDownload={() => void downloadTailoredResume(record.id).catch((reason) => setFeedback(reason instanceof Error ? reason.message : "Could not download this PDF."))} />)}
    </div>}
  </div>;
}

function TailoredResumeCard({ record, job, busy, onDecision, onDownload }: { record: TailoredResume; job?: Job; busy: boolean; onDecision: (decision: "approve" | "reject") => void; onDownload: () => void }) {
  return <Card>
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 className="text-[13px] font-bold">{job?.title ?? `Job ${record.job_id ?? "removed"}`}{job?.company ? ` · ${job.company}` : ""}</h2><p className="mt-1 text-[10px] text-slate-400">Created {new Date(record.created_at).toLocaleString()} · {record.status.replaceAll("_", " ")}</p></div>
      <button type="button" onClick={onDownload} className="rounded-lg border border-slate-200 px-3 py-2 text-[10px] font-semibold text-slate-600 hover:bg-slate-50">Download PDF</button>
    </div>
    {record.diff_data.length > 0 ? <div className="mt-4 space-y-3">
      <h3 className="text-[11px] font-bold text-slate-700">Changes from your base resume</h3>
      {record.diff_data.map((change) => <div key={change.field} className="grid gap-2 rounded-lg border border-slate-100 bg-slate-50 p-3 sm:grid-cols-2">
        <p className="text-[10px] font-semibold capitalize text-slate-500 sm:col-span-2">{change.field.replaceAll("_", " ")}</p>
        <div><p className="mb-1 text-[9px] font-bold uppercase text-slate-400">Before</p><pre className="whitespace-pre-wrap break-words text-[10px] leading-relaxed text-slate-600">{JSON.stringify(change.before, null, 2)}</pre></div>
        <div><p className="mb-1 text-[9px] font-bold uppercase text-accent">After</p><pre className="whitespace-pre-wrap break-words text-[10px] leading-relaxed text-slate-700">{JSON.stringify(change.after, null, 2)}</pre></div>
      </div>)}
    </div> : <p className="mt-3 text-[10px] text-slate-500">The base resume was retained; no validated content changes are available.</p>}
    {record.cover_letter && <details className="mt-4 rounded-lg border border-slate-100 p-3"><summary className="cursor-pointer text-[10px] font-semibold">Validated cover letter</summary><p className="mt-2 whitespace-pre-wrap text-[11px] leading-relaxed text-slate-600">{record.cover_letter}</p></details>}
    {record.validation_issues.length > 0 && <ul className="mt-3 list-inside list-disc rounded-lg bg-amber-50 p-3 text-[10px] text-amber-800">{record.validation_issues.map((issue, index) => <li key={`${index}-${issue}`}>{issue}</li>)}</ul>}
    {record.status === "pending_review" && <div className="mt-4 flex justify-end gap-2 border-t border-slate-100 pt-3">
      <button type="button" disabled={busy} onClick={() => onDecision("reject")} className="rounded-lg border border-slate-200 px-3 py-2 text-[10px] font-semibold text-slate-600 disabled:opacity-50">Reject</button>
      <button type="button" disabled={busy} onClick={() => onDecision("approve")} className="rounded-lg bg-accent px-3 py-2 text-[10px] font-semibold text-white disabled:opacity-50">Approve resume</button>
    </div>}
  </Card>;
}

function AccountsPage() {
  return <div className="mx-auto max-w-[1000px]">
    <PageHeader eyebrow="Your accounts" title="Connected accounts" subtitle="Complete sign-in manually in your private browser profile." />
    <Card><AccountConnections /></Card>
  </div>;
}

function Field({ label, value, onChange, placeholder, type = "text", min }: { label: string; value: string; onChange: (value: string) => void; placeholder?: string; type?: string; min?: string }) {
  return <label className={labelClass}>{label}<input className={inputClass} type={type} min={min} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} /></label>;
}

function IconButton({ label, onClick, children }: { label: string; onClick: () => void; children: React.ReactNode }) {
  return <button type="button" aria-label={label} onClick={onClick} className="grid h-8 w-8 place-items-center rounded-lg text-slate-400 transition hover:bg-slate-100 hover:text-slate-700">{children}</button>;
}

function Empty({ icon, title, detail }: { icon: React.ReactNode; title: string; detail: string }) {
  return <Card className="flex min-h-[190px] flex-col items-center justify-center text-center"><span className="mb-3 grid h-10 w-10 place-items-center rounded-xl bg-slate-50 text-slate-400">{icon}</span><p className="text-[12px] font-semibold">{title}</p><p className="mt-1 max-w-sm text-[11px] leading-relaxed text-slate-400">{detail}</p></Card>;
}

function Loading() {
  return <div className="flex items-center justify-center gap-2 py-10 text-[12px] text-slate-400"><LoaderCircle size={15} className="animate-spin" /> Loading…</div>;
}

function emptyQA(): QAInput {
  return { question: "", answer: "", category: "general", tags: [] };
}

function splitList(value: string) {
  return value.split(",").map((part) => part.trim()).filter(Boolean);
}
