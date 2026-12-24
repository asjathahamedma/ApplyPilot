import { useEffect, useRef, useState } from "react";
import { AlertTriangle, Check, Clock3, Lightbulb, ShieldAlert, X } from "lucide-react";

import type { PendingAction, PendingActionDecision } from "./api";

const actionLabels: Record<string, string> = {
  answer_question: "Answer this question",
  answer_required: "Answer this question",
  application_review: "Review application details",
  captcha_required: "Complete verification",
  challenge_required: "Complete verification",
  confirmation_required: "Confirm this action",
  email_approval: "Review application email",
  form_review: "Review application details",
  human_review: "Review needed",
  login_required: "Sign in to continue",
  manual_review: "Review needed",
  review_application: "Review application",
  submit_confirmation: "Confirm application submission",
  submission_confirmation: "Confirm application submission",
  tailored_resume_review: "Review tailored resume",
  verification_required: "Complete verification",
};

function screenshotSource(action: PendingAction) {
  const screenshot = action.screenshot ??
    (typeof action.details.screenshot === "string" ? action.details.screenshot : null);
  if (!screenshot) return null;
  if (/^data:image\/(png|jpeg|webp);base64,/i.test(screenshot)) return screenshot;
  if (/^https?:\/\//i.test(screenshot)) return screenshot;
  if (/^[A-Za-z0-9+/=\r\n]+$/.test(screenshot)) return `data:image/png;base64,${screenshot}`;
  return null;
}

function countdown(expiresAt: string) {
  return Math.max(0, Math.ceil((new Date(expiresAt).getTime() - Date.now()) / 1000));
}

export default function PendingActionModal({
  action,
  busy,
  error,
  onResolve,
}: {
  action: PendingAction;
  busy: boolean;
  error: string | null;
  onResolve: (decision: PendingActionDecision, answer: string) => void;
}) {
  const [answer, setAnswer] = useState("");
  const [secondsLeft, setSecondsLeft] = useState(
    action.expires_at ? countdown(action.expires_at) : null,
  );
  const timeoutCallback = useRef(onResolve);
  const busyRef = useRef(busy);
  timeoutCallback.current = onResolve;
  busyRef.current = busy;

  useEffect(() => {
    setAnswer("");
    setSecondsLeft(action.expires_at ? countdown(action.expires_at) : null);
    if (!action.expires_at) return;
    let timedOut = false;
    const updateCountdown = () => {
      const next = countdown(action.expires_at!);
      setSecondsLeft(next);
      if (next === 0 && !timedOut && !busyRef.current) {
        timedOut = true;
        timeoutCallback.current("skip", "");
      }
    };
    updateCountdown();
    const timer = window.setInterval(updateCountdown, 1000);
    return () => window.clearInterval(timer);
  }, [action.id, action.expires_at]);

  const screenshot = screenshotSource(action);
  const suggestion = action.ai_suggestion ??
    (typeof action.details.ai_suggestion === "string"
      ? action.details.ai_suggestion
      : null);
  const emailDraft =
    action.action_type === "email_approval" &&
    action.details.email_draft &&
    typeof action.details.email_draft === "object"
      ? action.details.email_draft as {
          recipient?: string;
          subject?: string;
          body?: string;
          resume_filename?: string;
        }
      : null;
  const tailoringDiff =
    action.action_type === "tailored_resume_review" &&
    Array.isArray(action.details.diff_data)
      ? action.details.diff_data as { field?: string; before?: unknown; after?: unknown }[]
      : [];
  const tailoringReview = action.action_type === "tailored_resume_review";
  const question =
    action.action_type === "email_approval"
      ? "Approval confirmation"
      : typeof action.details.question === "string" ? action.details.question : "Your answer";
  const requiresAnswer =
    action.action_type === "email_approval" ||
    action.action_type === "answer_question" ||
    action.action_type === "answer_required" ||
    typeof action.details.question === "string" ||
    typeof action.details.field_label === "string";
  const approvalText = answer.trim().toLocaleLowerCase();
  const validEmailApproval = ["send", "approve", "yes", "send email"].includes(approvalText);
  const answerDisabled =
    busy ||
    (action.action_type === "email_approval"
      ? !validEmailApproval
      : requiresAnswer && !answer.trim());
  const label =
    actionLabels[action.action_type] ?? action.action_type.replaceAll("_", " ");

  function resolve(decision: PendingActionDecision) {
    onResolve(decision, decision === "answer" || decision === "save" ? answer : "");
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center overflow-y-auto bg-slate-950/50 p-4 backdrop-blur-sm">
      <section
        aria-labelledby="pending-action-title"
        aria-modal="true"
        className="my-auto max-h-[calc(100vh-2rem)] w-full max-w-2xl overflow-y-auto rounded-2xl bg-white shadow-2xl"
        role="dialog"
      >
        <header className="flex items-start gap-3 border-b border-slate-100 px-5 py-4 sm:px-6">
          <span className="grid h-10 w-10 shrink-0 place-items-center rounded-xl bg-amber-50 text-amber-600">
            {action.action_type.includes("verification") || action.action_type.includes("captcha")
              ? <ShieldAlert size={19} />
              : <AlertTriangle size={19} />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="text-[10px] font-bold uppercase tracking-[0.14em] text-amber-700">{label}</p>
            <h2 id="pending-action-title" className="mt-1 text-[17px] font-bold leading-snug">
              {action.title}
            </h2>
          </div>
          {secondsLeft !== null && (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-slate-100 px-2.5 py-1 text-[10px] font-semibold text-slate-600">
              <Clock3 size={12} /> {secondsLeft}s
            </span>
          )}
        </header>

        <div className="space-y-4 px-5 py-5 sm:px-6">
          {action.message && <p className="text-[12px] leading-relaxed text-slate-600">{action.message}</p>}
          {typeof action.details.field_label === "string" && (
            <p className="text-[12px] font-semibold text-slate-700">{action.details.field_label}</p>
          )}
          {emailDraft && (
            <section className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3.5 text-[12px]">
              <p><span className="font-semibold text-slate-500">To:</span> {emailDraft.recipient}</p>
              <p><span className="font-semibold text-slate-500">Subject:</span> {emailDraft.subject}</p>
              {emailDraft.resume_filename && (
                <p><span className="font-semibold text-slate-500">Attachment:</span> {emailDraft.resume_filename}</p>
              )}
              {tailoringReview && (
                <section className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3.5">
                  <h3 className="text-[11px] font-bold text-slate-700">Changes from your base resume</h3>
                  {tailoringDiff.length > 0 ? tailoringDiff.map((change, index) => (
                    <div key={`${change.field ?? "change"}-${index}`} className="grid gap-2 border-t border-slate-200 pt-2 sm:grid-cols-2">
                      <p className="text-[10px] font-semibold capitalize text-slate-500 sm:col-span-2">{(change.field ?? "Resume section").replaceAll("_", " ")}</p>
                      <pre className="whitespace-pre-wrap break-words text-[10px] text-slate-600">Before: {JSON.stringify(change.before, null, 2)}</pre>
                      <pre className="whitespace-pre-wrap break-words text-[10px] text-slate-700">After: {JSON.stringify(change.after, null, 2)}</pre>
                    </div>
                  )) : <p className="text-[10px] text-slate-500">The base resume was retained; there are no validated changes.</p>}
                  {typeof action.details.cover_letter === "string" && action.details.cover_letter && (
                    <div className="border-t border-slate-200 pt-2">
                      <h4 className="mb-1 text-[10px] font-bold text-slate-700">Validated cover letter</h4>
                      <p className="whitespace-pre-wrap text-[10px] leading-relaxed text-slate-600">{action.details.cover_letter}</p>
                    </div>
                  )}
                  {Array.isArray(action.details.validation_issues) && action.details.validation_issues.length > 0 && (
                    <ul className="list-inside list-disc text-[10px] text-amber-800">
                      {(action.details.validation_issues as string[]).map((issue, index) => <li key={`${index}-${issue}`}>{issue}</li>)}
                    </ul>
                  )}
                </section>
              )}
              <p className="whitespace-pre-wrap border-t border-slate-200 pt-2 leading-relaxed text-slate-700">
                {emailDraft.body}
              </p>
            </section>
          )}
          {screenshot && (
            <figure className="overflow-hidden rounded-lg border border-slate-200 bg-slate-50">
              <img
                alt="Screenshot of the page awaiting your review"
                className="max-h-72 w-full object-contain"
                src={screenshot}
              />
              <figcaption className="border-t border-slate-200 px-3 py-2 text-[10px] text-slate-400">
                Current application page
              </figcaption>
            </figure>
          )}
          {suggestion && !emailDraft && (
            <div className="rounded-xl border border-blue-100 bg-blue-50/70 p-3.5">
              <div className="mb-2 flex items-center gap-2 text-[11px] font-bold text-blue-800">
                <Lightbulb size={14} /> AI suggestion · review before using
              </div>
              <p className="whitespace-pre-wrap text-[12px] leading-relaxed text-slate-700">{suggestion}</p>
              <button
                type="button"
                disabled={busy}
                onClick={() => setAnswer(suggestion)}
                className="mt-2 text-[10px] font-semibold text-accent hover:text-blue-800 disabled:opacity-50"
              >
                Use suggestion
              </button>
            </div>
          )}
          {!tailoringReview && <label className="block text-[11px] font-semibold text-slate-700" htmlFor="pending-action-answer">
            {action.action_type === "email_approval"
              ? "Type SEND to authorize this email"
              : question || "Your answer"}
            <textarea
              id="pending-action-answer"
              className="mt-2 min-h-24 w-full resize-y rounded-lg border border-slate-200 px-3 py-2.5 text-[12px] font-normal outline-none focus:border-blue-400 focus:ring-4 focus:ring-blue-50"
              value={answer}
              onChange={(event) => setAnswer(event.target.value)}
              placeholder={action.action_type === "email_approval"
                ? "Type SEND to approve Gmail delivery"
                : "Enter your answer or notes"}
            />
          </label>}
          {error && <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-[11px] text-rose-700">{error}</p>}
          {secondsLeft === 0 && (
            <p role="status" className="text-[10px] text-amber-700">The review timed out and was safely skipped.</p>
          )}
        </div>

        <footer className="flex flex-wrap items-center justify-between gap-2 border-t border-slate-100 bg-slate-50/60 px-5 py-4 sm:px-6">
          <button
            type="button"
            disabled={busy}
            onClick={() => resolve("stop")}
            className="inline-flex items-center gap-1.5 rounded-lg px-3 py-2 text-[11px] font-semibold text-rose-600 hover:bg-rose-50 disabled:opacity-50"
          >
            <X size={14} /> Stop
          </button>
          <div className="flex flex-wrap justify-end gap-2">
            <button
              type="button"
              disabled={busy}
              onClick={() => resolve("skip")}
              className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-[11px] font-semibold text-slate-600 hover:bg-slate-100 disabled:opacity-50"
            >
              {tailoringReview ? "Reject resume" : "Skip"}
            </button>
            {!tailoringReview && <button
              type="button"
              disabled={busy}
              onClick={() => resolve("save")}
              className="rounded-lg border border-slate-200 bg-white px-3.5 py-2 text-[11px] font-semibold text-slate-700 hover:bg-slate-100 disabled:opacity-50"
            >
              Save
            </button>}
            <button
              type="button"
              disabled={answerDisabled}
              onClick={() => resolve("answer")}
              className="inline-flex items-center gap-1.5 rounded-lg bg-accent px-4 py-2 text-[11px] font-semibold text-white shadow-sm hover:bg-blue-700 disabled:opacity-50"
            >
              <Check size={14} /> {action.action_type === "email_approval" ? "Send email" : tailoringReview ? "Approve resume" : "Answer"}
            </button>
          </div>
        </footer>
      </section>
    </div>
  );
}
