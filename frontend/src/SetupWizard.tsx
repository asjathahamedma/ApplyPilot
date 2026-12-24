import { useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  Check,
  CheckCircle2,
  Circle,
  CloudUpload,
  KeyRound,
  LoaderCircle,
  LockKeyhole,
  Mail,
  Search,
  ShieldCheck,
  Sparkles,
  UserRound,
} from "lucide-react";

import AccountConnections from "./AccountConnections";
import {
  createSearchConfig,
  getProfile,
  getQABank,
  getSecretStatuses,
  parseResume,
  saveProfile,
  saveQA,
  saveSecret,
  saveSetting,
  testSecret,
  uploadResume,
  type Profile,
} from "./api";

const steps = [
  { title: "Resume", icon: CloudUpload },
  { title: "AI providers", icon: KeyRound },
  { title: "Your profile", icon: UserRound },
  { title: "Quick answers", icon: CheckCircle2 },
  { title: "Accounts", icon: Mail },
  { title: "First search", icon: Search },
];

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

const providers = [
  { name: "openai", label: "OpenAI", hint: "Starts with sk-" },
  { name: "anthropic", label: "Anthropic", hint: "Claude models" },
  { name: "groq", label: "Groq", hint: "Primary AI provider" },
  { name: "gemini", label: "Google AI", hint: "Gemini fallback" },
];

const inputClass =
  "mt-1.5 w-full rounded-lg border border-slate-200 bg-white px-3 py-2.5 text-[13px] outline-none transition placeholder:text-slate-400 focus:border-blue-400 focus:ring-4 focus:ring-blue-50";
const labelClass = "block text-[12px] font-semibold text-slate-600";

function objectValue(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value)
    ? (value as Record<string, unknown>)
    : {};
}

function textValue(value: unknown): string {
  return typeof value === "string" ? value.trim() : "";
}

export function mapResumeToProfile(
  current: Profile,
  parsedData: Record<string, unknown>,
): Profile {
  const contact = objectValue(parsedData.contact);
  const fillMissing = (existing: string, extracted: unknown) =>
    existing.trim() || textValue(extracted);

  return {
    ...current,
    full_name: fillMissing(current.full_name, contact.full_name),
    email: fillMissing(current.email, contact.email),
    phone: fillMissing(current.phone, contact.phone),
    location: fillMissing(current.location, contact.location),
    headline: fillMissing(current.headline, parsedData.headline),
    summary: fillMissing(current.summary, parsedData.summary),
    linkedin_url: fillMissing(current.linkedin_url, contact.linkedin_url),
    portfolio_url: fillMissing(current.portfolio_url, contact.portfolio_url),
  };
}

function SetupWizard({ onComplete }: { onComplete: () => void }) {
  const queryClient = useQueryClient();
  const profileQuery = useQuery({ queryKey: ["profile"], queryFn: getProfile });
  const qaQuery = useQuery({ queryKey: ["qa-bank"], queryFn: getQABank });
  const secretQuery = useQuery({ queryKey: ["secrets"], queryFn: getSecretStatuses });
  const [step, setStep] = useState(0);
  const [profile, setProfile] = useState<Profile>(emptyProfile);
  const [answerDrafts, setAnswerDrafts] = useState<Record<number, string>>({});
  const [selectedFile, setSelectedFile] = useState<File | null>(null);
  const [uploadedResumeId, setUploadedResumeId] = useState<number | null>(null);
  const [resumeParseMessage, setResumeParseMessage] = useState("");
  const [gmailPassword, setGmailPassword] = useState("");
  const [keys, setKeys] = useState<Record<string, string>>({});
  const [keyword, setKeyword] = useState("");
  const [location, setLocation] = useState("");
  const [platform, setPlatform] = useState("linkedin");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [providerResult, setProviderResult] = useState<Record<string, string>>({});

  useEffect(() => {
    if (profileQuery.data) setProfile({ ...emptyProfile, ...profileQuery.data });
  }, [profileQuery.data]);

  useEffect(() => {
    if (qaQuery.data) {
      setAnswerDrafts(Object.fromEntries(qaQuery.data.map((item) => [item.id, item.answer])));
    }
  }, [qaQuery.data]);

  const secretIsConfigured = (name: string) =>
    secretQuery.data?.some((secret) => secret.name === name && secret.configured) ?? false;

  async function next() {
    setBusy(true);
    setError("");
    try {
      if (step === 0 && selectedFile && uploadedResumeId === null) {
        const uploaded = await uploadResume(selectedFile);
        setUploadedResumeId(uploaded.id);
        await queryClient.invalidateQueries({ queryKey: ["resumes"] });
      }
      if (step === 1) {
        if (Object.values(keys).some((value) => value.trim())) {
          setError("Use Save & test for the API key you entered, or clear it to continue.");
          setBusy(false);
          return;
        }
        if (uploadedResumeId !== null) {
          if (!selectedFile?.name.toLowerCase().endsWith(".pdf")) {
            setResumeParseMessage(
              "Automatic prefill currently requires a PDF resume. You can enter your profile details manually.",
            );
          } else if (
            secretQuery.data?.some(
              (secret) =>
                ["groq", "gemini", "google"].includes(secret.name) && secret.configured,
            )
          ) {
            try {
              const parsed = await parseResume(uploadedResumeId);
              setProfile((current) => mapResumeToProfile(current, parsed.parsed_data));
              setResumeParseMessage(
                "Resume details extracted. Review the prefilled profile fields before continuing.",
              );
              await queryClient.invalidateQueries({ queryKey: ["resumes"] });
            } catch (reason) {
              setResumeParseMessage(
                `Could not extract resume details: ${
                  reason instanceof Error ? reason.message : "Unknown parsing error"
                } You can still enter your profile manually.`,
              );
            }
          } else {
            setResumeParseMessage(
              "Add and test a Groq or Gemini key above to prefill your profile from this PDF. You can continue and enter details manually.",
            );
          }
        }
      }
      if (step === 2) {
        if (!profile.full_name.trim() || !profile.email.trim()) {
          setError("Add your name and email to continue.");
          setBusy(false);
          return;
        }
        const saved = await saveProfile(profile);
        setProfile({ ...emptyProfile, ...saved });
        await queryClient.invalidateQueries({ queryKey: ["profile"] });
      }
      if (step === 3 && qaQuery.data) {
        await Promise.all(
          qaQuery.data.map((item) =>
            saveQA(item.id, { ...item, answer: answerDrafts[item.id] ?? item.answer }),
          ),
        );
        await queryClient.invalidateQueries({ queryKey: ["qa-bank"] });
      }
      if (step === 4 && gmailPassword) {
        await saveSecret("gmail_app_password", gmailPassword);
        setGmailPassword("");
        await queryClient.invalidateQueries({ queryKey: ["secrets"] });
      }
      if (step === 5) {
        if (!keyword.trim()) {
          setError("Enter at least one role keyword to create your first search.");
          setBusy(false);
          return;
        }
        await createSearchConfig({
          name: keyword.trim() ? `${keyword.trim()} search` : "My first search",
          enabled: true,
          platform,
          keywords: keyword.split(",").map((part) => part.trim()).filter(Boolean),
          locations: location.split(",").map((part) => part.trim()).filter(Boolean),
          job_titles: [],
          filters: {},
        });
        await saveSetting("wizard_complete", true);
        await queryClient.invalidateQueries({ queryKey: ["settings"] });
        onComplete();
        return;
      }
      setStep((current) => Math.min(current + 1, steps.length - 1));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Something went wrong. Try again.");
    } finally {
      setBusy(false);
    }
  }

  async function checkProvider(provider: string) {
    setBusy(true);
    setError("");
    setProviderResult((results) => ({ ...results, [provider]: "Saving key and checking…" }));
    try {
      if (keys[provider]?.trim()) {
        await saveSecret(provider, keys[provider].trim());
        setKeys((current) => ({ ...current, [provider]: "" }));
        await queryClient.invalidateQueries({ queryKey: ["secrets"] });
      }
      const result = await testSecret(provider);
      setProviderResult((results) => ({ ...results, [provider]: result.message }));
    } catch (reason) {
      const message = reason instanceof Error ? reason.message : "Could not verify this key.";
      setProviderResult((results) => ({ ...results, [provider]: message }));
    } finally {
      setBusy(false);
    }
  }

  const active = steps[step];
  const ActiveIcon = active.icon;
  return (
    <div className="min-h-screen bg-[#f7f9fc] px-4 py-8 text-ink sm:px-8 sm:py-12">
      <div className="mx-auto max-w-[1060px]">
        <div className="mb-8 flex items-center gap-3">
          <span className="grid h-10 w-10 place-items-center rounded-xl bg-accent text-white shadow-lg shadow-blue-200"><Sparkles size={20} /></span>
          <span className="text-[19px] font-bold tracking-tight">ApplyPilot</span>
          <span className="ml-auto text-[11px] font-medium text-slate-400">Private workspace setup</span>
        </div>
        <div className="grid overflow-hidden rounded-2xl border border-slate-200/80 bg-white shadow-card lg:grid-cols-[300px_minmax(0,1fr)]">
          <aside className="border-b border-slate-100 bg-slate-50/70 p-6 lg:border-b-0 lg:border-r lg:p-7">
            <p className="text-[10px] font-bold uppercase tracking-[0.16em] text-slate-400">Welcome aboard</p>
            <h1 className="mt-2 text-[23px] font-bold tracking-tight">Set up your workspace</h1>
            <p className="mt-2 text-[12px] leading-relaxed text-slate-500">A few details help personalize your job search. You can change everything later.</p>
            <div className="mt-7 space-y-1.5">
              {steps.map(({ title, icon: Icon }, index) => {
                const done = index < step;
                const current = index === step;
                return (
                  <div key={title} className={`flex items-center gap-3 rounded-lg px-3 py-2.5 ${current ? "bg-blue-50 text-accent" : "text-slate-400"}`}>
                    {done ? <CheckCircle2 size={17} className="text-emerald-500" /> : current ? <Icon size={17} /> : <Circle size={17} />}
                    <span className={`text-[12px] ${current || done ? "font-semibold" : "font-medium"}`}>{title}</span>
                    {current && <span className="ml-auto text-[10px] font-semibold">Now</span>}
                  </div>
                );
              })}
            </div>
            <div className="mt-8 flex items-start gap-2.5 rounded-lg border border-emerald-100 bg-emerald-50/60 p-3 text-emerald-700">
              <ShieldCheck size={16} className="mt-0.5 shrink-0" />
              <p className="text-[10px] leading-relaxed">Your profile stays on this device. API keys and the optional Gmail app password use your operating system’s credential manager; job-site passwords are never collected or stored.</p>
            </div>
          </aside>

          <section className="flex min-h-[590px] flex-col p-6 sm:p-9">
            <div className="mb-6 flex items-center gap-3">
              <span className="grid h-10 w-10 place-items-center rounded-xl bg-blue-50 text-accent"><ActiveIcon size={19} /></span>
              <div>
                <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-slate-400">Step {step + 1} of {steps.length}</p>
                <h2 className="mt-0.5 text-[18px] font-bold">{active.title}</h2>
              </div>
            </div>
            <div className="flex-1">
              {step === 0 && (
                <div>
                  <p className="mb-5 max-w-lg text-[13px] leading-relaxed text-slate-500">Add your current resume. After you configure an AI provider, ApplyPilot can extract details from a PDF and prefill your profile for review. PDF, Word, or RTF files up to 20 MB can be stored; automatic parsing currently requires PDF.</p>
                  <label className="flex min-h-[210px] cursor-pointer flex-col items-center justify-center rounded-xl border-2 border-dashed border-slate-200 bg-slate-50/60 px-6 text-center transition hover:border-blue-300 hover:bg-blue-50/40">
                    <input type="file" accept=".pdf,.doc,.docx,.rtf" className="sr-only" onChange={(event) => { setSelectedFile(event.target.files?.[0] ?? null); setUploadedResumeId(null); setResumeParseMessage(""); }} />
                    <span className="grid h-12 w-12 place-items-center rounded-xl bg-white text-accent shadow-sm"><CloudUpload size={23} /></span>
                    <span className="mt-3 text-[13px] font-semibold">{selectedFile?.name ?? "Choose a resume to upload"}</span>
                    <span className="mt-1 text-[11px] text-slate-400">{selectedFile ? `${(selectedFile.size / 1024 / 1024).toFixed(1)} MB · ready to upload` : "or drag and drop it here"}</span>
                  </label>
                  <p className="mt-3 flex items-center gap-1.5 text-[10px] text-slate-400"><LockKeyhole size={12} /> Stored locally. Extracted details are shown for your review; missing facts are never guessed.</p>
                </div>
              )}

              {step === 1 && (
                <div>
                  <p className="mb-5 text-[13px] leading-relaxed text-slate-500">Add an AI provider key before the profile step to automatically extract details from your PDF resume. Keys are saved to your device’s credential manager and can be removed anytime.</p>
                  <div className="space-y-3">
                    {providers.map((provider) => (
                      <div key={provider.name} className="rounded-xl border border-slate-200 p-4">
                        <div className="flex items-start justify-between gap-4">
                          <div><p className="text-[12px] font-bold">{provider.label}</p><p className="mt-0.5 text-[10px] text-slate-400">{secretIsConfigured(provider.name) ? "A key is stored securely" : provider.hint}</p></div>
                          {secretIsConfigured(provider.name) && <span className="inline-flex items-center gap-1 rounded-full bg-emerald-50 px-2 py-1 text-[9px] font-semibold text-emerald-700"><Check size={11} /> Saved</span>}
                        </div>
                        <div className="mt-3 flex flex-col gap-2 sm:flex-row">
                          <input type="password" autoComplete="new-password" className={`${inputClass} mt-0 flex-1`} value={keys[provider.name] ?? ""} onChange={(event) => setKeys({ ...keys, [provider.name]: event.target.value })} placeholder={secretIsConfigured(provider.name) ? "Enter a new key to replace the saved one" : "Paste your API key"} />
                          <button type="button" disabled={busy || (!keys[provider.name]?.trim() && !secretIsConfigured(provider.name))} onClick={() => void checkProvider(provider.name)} className="rounded-lg border border-slate-200 px-3 py-2 text-[11px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-40">{keys[provider.name]?.trim() ? "Save & test" : "Test key"}</button>
                        </div>
                        {providerResult[provider.name] && <p className={`mt-2 text-[10px] ${providerResult[provider.name].includes("verified") ? "text-emerald-600" : "text-slate-500"}`}>{providerResult[provider.name]}</p>}
                      </div>
                    ))}
                  </div>
                  <p className="mt-4 flex items-center gap-1.5 text-[10px] text-slate-400"><LockKeyhole size={12} /> Optional. Without a configured key, you can enter your profile manually.</p>
                </div>
              )}

              {step === 2 && (
                <div className="grid gap-4 sm:grid-cols-2">
                  {resumeParseMessage && <p role="status" className="sm:col-span-2 rounded-lg border border-blue-100 bg-blue-50 px-3 py-2.5 text-[11px] text-blue-800">{resumeParseMessage}</p>}
                  <Field label="Full name *" value={profile.full_name} onChange={(value) => setProfile({ ...profile, full_name: value })} placeholder="Avery Applicant" />
                  <Field label="Email address *" type="email" value={profile.email} onChange={(value) => setProfile({ ...profile, email: value })} placeholder="avery@example.com" />
                  <Field label="Phone" value={profile.phone} onChange={(value) => setProfile({ ...profile, phone: value })} placeholder="+1 (555) 123-4567" />
                  <Field label="Location" value={profile.location} onChange={(value) => setProfile({ ...profile, location: value })} placeholder="City, country" />
                  <div className="sm:col-span-2"><Field label="Professional headline" value={profile.headline} onChange={(value) => setProfile({ ...profile, headline: value })} placeholder="Product designer · 6 years experience" /></div>
                  <div className="sm:col-span-2"><label className={labelClass}>Short professional summary<textarea className={inputClass} rows={3} value={profile.summary} onChange={(event) => setProfile({ ...profile, summary: event.target.value })} placeholder="What should employers know about you?" /></label></div>
                  <Field label="LinkedIn profile" value={profile.linkedin_url} onChange={(value) => setProfile({ ...profile, linkedin_url: value })} placeholder="https://linkedin.com/in/…" />
                  <Field label="Portfolio or website" value={profile.portfolio_url} onChange={(value) => setProfile({ ...profile, portfolio_url: value })} placeholder="https://…" />
                </div>
              )}

              {step === 3 && (
                <div>
                  <p className="mb-4 text-[13px] leading-relaxed text-slate-500">We’ve added common application questions to get you started. Personalize the suggested answers; you can update them any time.</p>
                  {qaQuery.isLoading ? <Loading /> : <div className="max-h-[390px] space-y-3 overflow-auto pr-1">
                    {(qaQuery.data ?? []).map((item) => (
                      <label key={item.id} className={labelClass}>
                        {item.question}
                        <textarea className={inputClass} rows={2} value={answerDrafts[item.id] ?? item.answer} onChange={(event) => setAnswerDrafts({ ...answerDrafts, [item.id]: event.target.value })} />
                      </label>
                    ))}
                  </div>}
                </div>
              )}

              {step === 4 && (
                <div>
                  <p className="mb-5 text-[13px] leading-relaxed text-slate-500">Sign in once in ApplyPilot’s dedicated Chrome window. Searches reuse this saved profile; signing in to your regular Chrome window will not share its session.</p>
                  <AccountConnections />
                  <div className="mt-5 rounded-xl border border-blue-100 bg-blue-50/50 p-4">
                    <div className="flex items-start gap-2.5"><Mail size={17} className="mt-0.5 text-accent" /><div><p className="text-[12px] font-semibold">Optional Gmail app password</p><p className="mt-1 text-[10px] leading-relaxed text-slate-500">Stored securely in your credential manager. This is not your Google account password.</p></div></div>
                    <div className="mt-3 flex gap-2"><input className={`${inputClass} mt-0`} type="password" autoComplete="new-password" value={gmailPassword} onChange={(event) => setGmailPassword(event.target.value)} placeholder={secretIsConfigured("gmail_app_password") ? "Password already stored securely" : "16-character app password"} /><span className="self-center whitespace-nowrap text-[10px] font-medium text-slate-400">{secretIsConfigured("gmail_app_password") ? "Saved" : "Optional"}</span></div>
                  </div>
                </div>
              )}

              {step === 5 && (
                <div>
                  <p className="mb-5 text-[13px] leading-relaxed text-slate-500">Choose a job site and the roles you want to find. This creates an active saved search; nothing starts until you press Start on the Jobs page.</p>
                  <div className="space-y-4">
                    <label className={labelClass}>Job site<select className={inputClass} value={platform} onChange={(event) => setPlatform(event.target.value)}><option value="linkedin">LinkedIn</option><option value="indeed">Indeed</option><option value="glassdoor">Glassdoor</option><option value="reed">Reed</option><option value="topjobs_lk">TopJobs.lk</option></select></label>
                    <label className={labelClass}>Role keywords <input className={inputClass} value={keyword} onChange={(event) => setKeyword(event.target.value)} placeholder="e.g. product designer, UX research" /><span className="mt-1 block text-[10px] font-normal text-slate-400">Separate multiple keywords with commas.</span></label>
                    <label className={labelClass}>Preferred locations <input className={inputClass} value={location} onChange={(event) => setLocation(event.target.value)} placeholder="e.g. New York, Remote" /><span className="mt-1 block text-[10px] font-normal text-slate-400">You can add more locations later.</span></label>
                    <div className="rounded-xl border border-slate-200 bg-slate-50 p-4"><p className="text-[11px] font-semibold">Your search is saved as a draft</p><p className="mt-1 text-[10px] leading-relaxed text-slate-500">No accounts will be accessed and no applications will be sent. You stay in control.</p></div>
                  </div>
                </div>
              )}
            </div>

            {error && <p role="alert" className="mt-4 rounded-lg border border-rose-100 bg-rose-50 px-3 py-2.5 text-[11px] text-rose-700">{error}</p>}
            <div className="mt-8 flex items-center justify-between border-t border-slate-100 pt-5">
              <button type="button" disabled={step === 0 || busy} onClick={() => setStep((current) => current - 1)} className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-[11px] font-semibold text-slate-500 hover:bg-slate-50 disabled:invisible"><ArrowLeft size={14} /> Back</button>
              <button type="button" disabled={busy} onClick={() => void next()} className="inline-flex items-center gap-2 rounded-lg bg-accent px-4 py-2.5 text-[11px] font-semibold text-white shadow-sm shadow-blue-200 hover:bg-blue-700 disabled:opacity-60">
                {busy && <LoaderCircle size={14} className="animate-spin" />}
                {step === steps.length - 1 ? "Finish setup" : step === 0 && !selectedFile ? "Skip for now" : "Continue"}
                {!busy && (step === steps.length - 1 ? <Check size={14} /> : <ArrowRight size={14} />)}
              </button>
            </div>
          </section>
        </div>
      </div>
    </div>
  );
}

function Field({ label, value, onChange, placeholder, type = "text" }: { label: string; value: string; onChange: (value: string) => void; placeholder?: string; type?: string }) {
  return <label className={labelClass}>{label}<input className={inputClass} type={type} value={value} onChange={(event) => onChange(event.target.value)} placeholder={placeholder} /></label>;
}

function Loading() {
  return <div className="flex items-center gap-2 py-8 text-[12px] text-slate-400"><LoaderCircle size={15} className="animate-spin" /> Loading your answers…</div>;
}

export default SetupWizard;
