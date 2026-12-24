export type Status = {
  status: string;
  database: string;
  jobs: number;
  applications: number;
  pending_actions: number;
};

export type Job = {
  id: number;
  title: string;
  company: string;
  location: string;
  status: string;
  match_score: number | null;
  created_at: string;
};

export type PendingAction = {
  id: number;
  title: string;
  message: string;
  action_type: string;
  created_at: string;
};

const params = new URLSearchParams(window.location.search);
const apiBase = (
  window.APPLYPILOT_API_BASE ??
  params.get("apiBase") ??
  "http://127.0.0.1:8000"
).replace(/\/$/, "");
const apiToken = window.APPLYPILOT_API_TOKEN ?? params.get("token");

async function request<T>(path: string, options?: RequestInit): Promise<T> {
  const response = await fetch(`${apiBase}${path}`, {
    ...options,
    headers: {
      ...(apiToken ? { "X-ApplyPilot-Token": apiToken } : {}),
      ...options?.headers,
      ...(options?.body ? { "Content-Type": "application/json" } : {}),
    },
  });
  if (!response.ok) {
    throw new Error(`API request failed (${response.status})`);
  }
  return response.status === 204 ? (undefined as T) : response.json();
}

export const getStatus = () => request<Status>("/status");
export const getJobs = () => request<Job[]>("/jobs?limit=100");
export const getPendingActions = () => request<PendingAction[]>("/pending-actions");
export const resolvePendingAction = (id: number) =>
  request<PendingAction>(`/pending-actions/${id}`, {
    method: "PATCH",
    body: JSON.stringify({ status: "resolved" }),
  });

declare global {
  interface Window {
    APPLYPILOT_API_BASE?: string;
    APPLYPILOT_API_TOKEN?: string;
  }
}
