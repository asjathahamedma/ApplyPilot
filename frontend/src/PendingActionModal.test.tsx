import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import PendingActionModal from "./PendingActionModal";
import type { PendingAction } from "./api";

function action(actionType: string): PendingAction {
  return {
    id: 1,
    job_id: null,
    application_id: null,
    title: "Review this application",
    message: "Please confirm this response.",
    action_type: actionType,
    details: { question: "What is your preferred answer?" },
    screenshot: null,
    ai_suggestion: null,
    timeout_seconds: 300,
    expires_at: null,
    status: "pending",
    created_at: "2026-01-01T00:00:00Z",
    resolved_at: null,
  };
}

describe("PendingActionModal", () => {
  it("requires a human answer and returns the exact response", () => {
    const onResolve = vi.fn();
    render(
      <PendingActionModal
        action={action("answer_question")}
        busy={false}
        error={null}
        onResolve={onResolve}
      />,
    );

    const answerButton = screen.getByRole("button", { name: /answer/i });
    expect((answerButton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("What is your preferred answer?"), {
      target: { value: "A reviewed answer" },
    });
    expect((answerButton as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(answerButton);
    expect(onResolve).toHaveBeenCalledWith("answer", "A reviewed answer");
  });

  it("requires explicit SEND confirmation for email approvals", () => {
    const onResolve = vi.fn();
    const emailAction = {
      ...action("email_approval"),
      details: {
        email_draft: {
          recipient: "recruiter@example.test",
          subject: "Application",
          body: "Please consider my application.",
        },
      },
    };
    render(
      <PendingActionModal
        action={emailAction}
        busy={false}
        error={null}
        onResolve={onResolve}
      />,
    );

    const sendButton = screen.getByRole("button", { name: "Send email" });
    expect((sendButton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText("Type SEND to approve Gmail delivery"), {
      target: { value: "yes" },
    });
    expect((sendButton as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(screen.getByPlaceholderText("Type SEND to approve Gmail delivery"), {
      target: { value: "SEND" },
    });
    expect((sendButton as HTMLButtonElement).disabled).toBe(false);
    fireEvent.click(sendButton);
    expect(onResolve).toHaveBeenCalledWith("answer", "SEND");
  });
});
