import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, ExternalLink, LoaderCircle, RotateCw, ShieldCheck } from "lucide-react";

import {
  checkAccountLogin,
  getAccounts,
  openAccountLogin,
  type Account,
} from "./api";

const statusLabel: Record<Account["status"], string> = {
  not_checked: "Not checked",
  connected: "Connected",
  login_required: "Sign-in needed",
  verification_required: "Verification needed",
  unknown: "Sign-in not confirmed",
};

export default function AccountConnections() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey: ["accounts"], queryFn: getAccounts });
  const [feedback, setFeedback] = useState<Record<string, string>>({});
  const openLogin = useMutation({
    mutationFn: openAccountLogin,
    onSuccess: (result) =>
      setFeedback((current) => ({ ...current, [result.platform]: result.message })),
    onError: (error, platform) =>
      setFeedback((current) => ({
        ...current,
        [platform]: error instanceof Error ? error.message : "Could not open this account.",
      })),
  });
  const checkLogin = useMutation({
    mutationFn: checkAccountLogin,
    onSuccess: async (result) => {
      setFeedback((current) => ({ ...current, [result.platform]: result.message }));
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["accounts"] }),
        queryClient.invalidateQueries({ queryKey: ["pending-actions"] }),
        queryClient.invalidateQueries({ queryKey: ["status"] }),
      ]);
    },
    onError: (error, platform) =>
      setFeedback((current) => ({
        ...current,
        [platform]: error instanceof Error ? error.message : "Could not check this account.",
      })),
  });

  return (
    <div>
      <div className="mb-4 flex items-start gap-3 rounded-xl border border-blue-100 bg-blue-50/60 p-4">
        <ShieldCheck size={17} className="mt-0.5 shrink-0 text-accent" />
        <p className="text-[11px] leading-relaxed text-slate-600">
          Sign in yourself in ApplyPilot’s persistent Chrome profile (Edge is used if Chrome
          is unavailable), then click Check sign-in. Searches reuse this same profile.
          ApplyPilot never asks for or stores account passwords, and it does not bypass
          CAPTCHA or other verification.
        </p>
      </div>
      {query.isLoading ? (
        <div className="flex items-center gap-2 py-8 text-[12px] text-slate-400">
          <LoaderCircle size={15} className="animate-spin" /> Loading accounts…
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {(query.data ?? []).map((account) => (
            <section key={account.platform} className="rounded-xl border border-slate-200 p-4">
              <div className="flex items-center justify-between gap-3">
                <h3 className="text-[12px] font-semibold">{account.name}</h3>
                <span
                  className={`inline-flex items-center gap-1 rounded-full px-2 py-1 text-[9px] font-semibold ${
                    account.status === "connected"
                      ? "bg-emerald-50 text-emerald-700"
                      : account.status === "login_required" ||
                          account.status === "verification_required"
                        ? "bg-amber-50 text-amber-700"
                        : "bg-slate-100 text-slate-500"
                  }`}
                >
                  {account.status === "connected" && <Check size={11} />}
                  {statusLabel[account.status]}
                </span>
              </div>
              {account.checked_at && (
                <p className="mt-1 text-[9px] text-slate-400">
                  Checked {new Date(account.checked_at).toLocaleString()}
                </p>
              )}
              {account.message && (
                <p className="mt-2 text-[10px] leading-relaxed text-slate-500">
                  {account.message}
                </p>
              )}
              <div className="mt-3 flex flex-wrap gap-2">
                <button
                  type="button"
                  disabled={openLogin.isPending}
                  onClick={() => openLogin.mutate(account.platform)}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-3 py-2 text-[10px] font-semibold text-white hover:bg-blue-700 disabled:opacity-50"
                >
                  <ExternalLink size={12} /> Open login
                </button>
                <button
                  type="button"
                  disabled={checkLogin.isPending}
                  onClick={() => checkLogin.mutate(account.platform)}
                  className="inline-flex items-center gap-1.5 rounded-lg border border-slate-200 px-3 py-2 text-[10px] font-semibold text-slate-600 hover:bg-slate-50 disabled:opacity-50"
                >
                  <RotateCw size={12} /> Check sign-in
                </button>
              </div>
              {feedback[account.platform] && (
                <p role="status" className="mt-2 text-[10px] leading-relaxed text-slate-500">
                  {feedback[account.platform]}
                </p>
              )}
            </section>
          ))}
        </div>
      )}
      {query.isError && (
        <p role="alert" className="mt-3 text-[11px] text-rose-700">
          {query.error instanceof Error ? query.error.message : "Could not load accounts."}
        </p>
      )}
    </div>
  );
}
