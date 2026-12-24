export type Status = {
  status: string;
  database: string;
  jobs: number;
  applications: number;
  pending_actions: number;
};

export type Job = {
  id: number;
  source?: string;
  title: string;
  company: string;
  location: string;
  job_url?: string;
  description?: string;
  details?: Record<string, unknown>;
  status: string;
  match_score: number | null;
  created_at: string;
};
export type ApplicationAnswer = {
  id: number;
  question: string;
  answer: string;
  source: string;
};
export type Application = {
  id: number;
  job_id: number | null;
  status: string;
  applied_at: string | null;
  tracking_url: string;
  notes: string;
  form_state: Record<string, unknown>;
  form_snapshots: Record<string, unknown>[];
  created_at: string;
  updated_at: string;
  job: Job | null;
  answers: ApplicationAnswer[];
};
export type ApplicationDraft = {
  title: string;
  company: string;
  location: string;
  job_url: string;
  notes: string;
};
export type RunLog = {
  id: number;
  level: string;
  category: string;
  message: string;
  details: Record<string, unknown>;
  created_at: string;
};
export type UpdateCheck = {
  current_version: string;
  latest_version: string | null;
  update_available: boolean;
  checked: boolean;
  url?: string;
};

export type PendingAction = {
  id: number;
  job_id: number | null;
  application_id: number | null;
  title: string;
  message: string;
  action_type: string;
  details: Record<string, unknown>;
  screenshot: string | null;
  ai_suggestion: string | null;
  timeout_seconds: number;
  expires_at: string | null;
  status: string;
  created_at: string;
  resolved_at: string | null;
};

export type PendingActionDecision = "answer" | "save" | "skip" | "stop";

export type Profile = {
  id?: number;
  full_name: string;
  email: string;
  phone: string;
  location: string;
  headline: string;
  summary: string;
  linkedin_url: string;
  portfolio_url: string;
  years_experience: number | null;
};

export type QAEntry = {
  id: number;
  question: string;
  answer: string;
  category: string;
  tags: string[];
  created_at: string;
  updated_at: string;
};

export type QAInput = Omit<QAEntry, "id" | "created_at" | "updated_at">;
export type Resume = {
  id: number;
  title: string;
  original_filename: string;
  mime_type: string;
  is_primary: boolean;
  created_at: string;
  updated_at: string;
};
export type TailoredResume = {
  id: number;
  application_id: number | null;
  job_id: number | null;
  resume_id: number | null;
  content_data: Record<string, unknown>;
  output_path: string;
  cover_letter: string;
  diff_data: { field: string; before: unknown; after: unknown }[];
  status: string;
  validation_issues: string[];
  created_at: string;
};
export type SearchConfig = {
  id: number;
  name: string;
  enabled: boolean;
  platform: string;
  keywords: string[];
  locations: string[];
  job_titles: string[];
  filters: Record<string, unknown>;
  created_at: string;
  updated_at: string;
};
export type SearchConfigInput = Omit<SearchConfig, "id" | "created_at" | "updated_at">;
export type SearchRun = {
  id: number;
  search_config_id: number | null;
  platforms: string[];
  status: "queued" | "running" | "paused" | "completed" | "stopped" | "failed";
  control: "run" | "pause" | "stop";
  settings: Record<string, unknown>;
  found_count: number;
  queued_count: number;
  skipped_count: number;
  duplicate_count: number;
  error: string;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
};
export type DashboardSummary = {
  total_jobs: number;
  jobs_by_status: Record<string, number>;
  jobs_by_source: Record<string, number>;
  average_match_score: number | null;
  active_search_runs: number;
  latest_search_runs: SearchRun[];
};
export type SecretStatus = { name: string; configured: boolean };
export type SecretTestResult = { configured: boolean; valid: boolean; message: string };
export type Account = {
  platform: string;
  name: string;
  status: "not_checked" | "connected" | "login_required" | "verification_required" | "unknown";
  checked_at: string | null;
  message: string;
};
export type AccountLoginResult = { platform: string; status: string; message: string };

const params = new URLSearchParams(window.location.search);
const apiBase = (
  window.APPLYPILOT_API_BASE ??
  params.get("apiBase") ??
  "http://127.0.0.1:8000"
).replace(/\/$/, "");
const apiToken = window.APPLYPILOT_API_TOKEN ?? params.get("token");

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const headers = new Headers(options?.headers);
  if (apiToken) headers.set("X-ApplyPilot-Token", apiToken);
  if (options?.body && !(options.body instanceof FormData)) {
    headers.set("Content-Type", "application/json");
  }
  const response = await fetch(`${apiBase}${path}`, {
    ...options,
    headers,
  });
  if (!response.ok) {
    let detail = `API request failed (${response.status})`;
    try {
      const body = (await response.json()) as { detail?: string };
      if (body.detail) detail = body.detail;
    } catch {
      // Keep the generic status message when the API did not return JSON.
    }
    throw new Error(detail);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const getStatus = () => request<Status>("/status");
export const getJobs = () => request<Job[]>("/jobs?limit=100");
export const getApplications = () => request<Application[]>("/applications?limit=500");
export const createManualApplication = (draft: ApplicationDraft) =>
  request<Application>("/applications/manual", { method: "POST", body: JSON.stringify(draft) });
export const createApplication = (job_id: number, tracking_url = "") =>
  request<Application>("/applications", { method: "POST", body: JSON.stringify({ job_id, tracking_url }) });
export const updateApplication = (id: number, patch: Partial<Pick<Application, "status" | "notes" | "tracking_url">>) =>
  request<Application>(`/applications/${id}`, { method: "PATCH", body: JSON.stringify(patch) });
export const startApplicationForm = (id: number) =>
  request<Record<string, unknown>>(`/applications/${id}/forms/start`, { method: "POST" });
export const resumeApplicationForm = (id: number) =>
  request<Record<string, unknown>>(`/applications/${id}/forms/resume`, { method: "POST" });
export async function getApplicationScreenshot(applicationId: number, index: number) {
  const response = await fetch(`${apiBase}/applications/${applicationId}/screenshots/${index}`, {
    headers: apiToken ? { "X-ApplyPilot-Token": apiToken } : {},
  });
  if (!response.ok) throw new Error(`Could not load screenshot (${response.status})`);
  return URL.createObjectURL(await response.blob());
}
export const getRunLogs = (limit = 100) => request<RunLog[]>(`/logs?limit=${limit}`);
export const getUpdateCheck = () => request<UpdateCheck>("/updates/check");
export const getPendingActions = () => request<PendingAction[]>("/pending-actions");
export const createPendingAction = (
  action: Partial<PendingAction> & {
    action_type: string;
    title: string;
  },
) =>
  request<PendingAction>("/pending-actions", {
    method: "POST",
    body: JSON.stringify(action),
  });
export const updatePendingAction = (id: number, action: Partial<PendingAction>) =>
  request<PendingAction>(`/pending-actions/${id}`, {
    method: "PATCH",
    body: JSON.stringify(action),
  });
export const deletePendingAction = (id: number) =>
  request<void>(`/pending-actions/${id}`, { method: "DELETE" });
export const resolvePendingAction = (
  id: number,
  decision: PendingActionDecision = "skip",
  answer = "",
) =>
  request<PendingAction>(`/pending-actions/${id}/resolve`, {
    method: "POST",
    body: JSON.stringify({ decision, answer }),
  });
export const getSettings = () => request<{ key: string; value: unknown }[]>("/settings");
export const saveSetting = (key: string, value: unknown) =>
  request(`/settings/${encodeURIComponent(key)}`, {
    method: "PUT",
    body: JSON.stringify({ value }),
  });
export const getProfile = () => request<Profile | null>("/profile");
export const saveProfile = (profile: Profile) =>
  request<Profile>("/profile", { method: "PUT", body: JSON.stringify(profile) });
export const getQABank = () => request<QAEntry[]>("/qa-bank");
export const createQA = (entry: QAInput) =>
  request<QAEntry>("/qa-bank", { method: "POST", body: JSON.stringify(entry) });
export const saveQA = (id: number, entry: QAInput) =>
  request<QAEntry>(`/qa-bank/${id}`, { method: "PUT", body: JSON.stringify(entry) });
export const deleteQA = (id: number) =>
  request<void>(`/qa-bank/${id}`, { method: "DELETE" });
export const getResumes = () => request<Resume[]>("/resumes");
export const parseResume = (id: number) =>
  request<{ resume_id: number; content_text: string; parsed_data: Record<string, unknown> }>(`/resumes/${id}/parse`, { method: "POST" });
export const getResumeContent = (id: number) =>
  request<{ resume_id: number; content_text: string; parsed_data: Record<string, unknown> }>(`/resumes/${id}/content`);
export const saveResumeContent = (id: number, parsed_data: Record<string, unknown>) =>
  request(`/resumes/${id}/content`, { method: "PUT", body: JSON.stringify({ parsed_data }) });
export const getTailoredResumes = () => request<TailoredResume[]>("/tailored-resumes");
export const tailorJob = (
  jobId: number,
  input: { resume_id?: number; application_id?: number; generate_cover_letter: boolean },
) =>
  request<TailoredResume>(`/jobs/${jobId}/tailor`, {
    method: "POST",
    body: JSON.stringify(input),
  });
export const decideTailoredResume = (id: number, decision: "approve" | "reject") =>
  request<TailoredResume>(`/tailored-resumes/${id}/decision`, {
    method: "POST",
    body: JSON.stringify({ decision }),
  });
export async function downloadTailoredResume(id: number) {
  const response = await fetch(`${apiBase}/tailored-resumes/${id}/pdf`, {
    headers: apiToken ? { "X-ApplyPilot-Token": apiToken } : {},
  });
  if (!response.ok) throw new Error(`Could not download tailored resume (${response.status})`);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = `resume-${id}.pdf`;
  link.click();
  URL.revokeObjectURL(objectUrl);
}
export async function downloadResume(id: number, filename: string) {
  const response = await fetch(`${apiBase}/resumes/${id}/file`, {
    headers: apiToken ? { "X-ApplyPilot-Token": apiToken } : {},
  });
  if (!response.ok) throw new Error(`Could not download resume (${response.status})`);
  const objectUrl = URL.createObjectURL(await response.blob());
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(objectUrl);
}
export const uploadResume = (file: File) => {
  const data = new FormData();
  data.append("file", file);
  return request<Resume>("/resumes", { method: "POST", body: data });
};
export const renameResume = (id: number, title: string) =>
  request<Resume>(`/resumes/${id}`, { method: "PATCH", body: JSON.stringify({ title }) });
export const setPrimaryResume = (id: number) =>
  request<Resume>(`/resumes/${id}/primary`, { method: "POST" });
export const deleteResume = (id: number) =>
  request<void>(`/resumes/${id}`, { method: "DELETE" });
export const getSearchConfigs = () => request<SearchConfig[]>("/search-configs");
export const createSearchConfig = (config: SearchConfigInput) =>
  request<SearchConfig>("/search-configs", { method: "POST", body: JSON.stringify(config) });
export const saveSearchConfig = (id: number, config: SearchConfigInput) =>
  request<SearchConfig>(`/search-configs/${id}`, { method: "PUT", body: JSON.stringify(config) });
export const deleteSearchConfig = (id: number) =>
  request<void>(`/search-configs/${id}`, { method: "DELETE" });
export const getDashboardSummary = () => request<DashboardSummary>("/dashboard");
export const getSearchRuns = (limit = 20) =>
  request<SearchRun[]>(`/search-runs?limit=${limit}`);
export const startSearchRun = (input: {
  search_config_id?: number;
  platform?: string;
  platforms?: string[];
  config?: SearchConfigInput;
  minimum_score?: number;
  max_pages?: number;
}) =>
  request<SearchRun>("/search-runs", {
    method: "POST",
    body: JSON.stringify(input),
  });
export const controlSearchRun = (
  id: number,
  action: "pause" | "resume" | "stop",
) =>
  request<SearchRun>(`/search-runs/${id}/${action}`, { method: "POST" });
export const getSecretStatuses = () => request<SecretStatus[]>("/secrets");
export const saveSecret = (name: string, value: string) =>
  request<SecretStatus>(`/secrets/${name}`, { method: "PUT", body: JSON.stringify({ value }) });
export const deleteSecret = (name: string) =>
  request<void>(`/secrets/${name}`, { method: "DELETE" });
export const testSecret = (provider: string) =>
  request<SecretTestResult>(`/secrets/${provider}/test`, { method: "POST" });
export const getAccounts = () => request<Account[]>("/accounts");
export const openAccountLogin = (platform: string) =>
  request<AccountLoginResult>(`/accounts/${platform}/login`, { method: "POST" });
export const checkAccountLogin = (platform: string) =>
  request<Account>(`/accounts/${platform}/check`, { method: "POST" });
export async function downloadApplicationsCsv() {
  const response = await fetch(`${apiBase}/applications/export/csv`, {
    headers: apiToken ? { "X-ApplyPilot-Token": apiToken } : {},
  });
  if (!response.ok) throw new Error(`Could not export applications (${response.status})`);
  downloadBlob(await response.blob(), "applypilot-applications.csv");
}
export async function downloadAllData() {
  const response = await fetch(`${apiBase}/data/export`, {
    headers: apiToken ? { "X-ApplyPilot-Token": apiToken } : {},
  });
  if (!response.ok) throw new Error(`Could not export workspace data (${response.status})`);
  downloadBlob(await response.blob(), `applypilot-export-${new Date().toISOString().slice(0, 10)}.json`);
}
export const deleteAllData = () => request<void>("/data", { method: "DELETE" });
function downloadBlob(blob: Blob, filename: string) {
  const objectUrl = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = objectUrl;
  link.download = filename;
  link.click();
  URL.revokeObjectURL(objectUrl);
}
export function connectPendingActionEvents(
  onEvent: (event: { event: string; pending_action?: PendingAction }) => void,
) {
  const socketBase = apiBase.replace(/^http/, "ws");
  const socketUrl = new URL(`${socketBase}/ws/pending-actions`);
  if (apiToken) socketUrl.searchParams.set("token", apiToken);
  const socket = new WebSocket(socketUrl);
  socket.onmessage = (message) => {
    try {
      onEvent(JSON.parse(message.data) as { event: string; pending_action?: PendingAction });
    } catch {
      // Ignore malformed events and keep the connection alive.
    }
  };
  return socket;
}

declare global {
  interface Window {
    APPLYPILOT_API_BASE?: string;
    APPLYPILOT_API_TOKEN?: string;
  }
}
