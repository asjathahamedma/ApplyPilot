import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { describe, expect, it, vi } from "vitest";

import SetupWizard, { mapResumeToProfile } from "./SetupWizard";
import type { Profile } from "./api";

const api = vi.hoisted(() => ({
  createSearchConfig: vi.fn(),
  getProfile: vi.fn(),
  getQABank: vi.fn(),
  getSecretStatuses: vi.fn(),
  parseResume: vi.fn(),
  saveProfile: vi.fn(),
  saveQA: vi.fn(),
  saveSecret: vi.fn(),
  saveSetting: vi.fn(),
  testSecret: vi.fn(),
  uploadResume: vi.fn(),
  checkAccountLogin: vi.fn(),
  getAccounts: vi.fn(),
  openAccountLogin: vi.fn(),
}));

vi.mock("./api", () => api);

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

describe("mapResumeToProfile", () => {
  it("prefills extracted fields without replacing existing user values", () => {
    const profile = mapResumeToProfile(
      { ...emptyProfile, email: "current@example.com" },
      {
        contact: {
          full_name: "Taylor Example",
          email: "resume@example.com",
          phone: "555-0100",
          location: "London",
          linkedin_url: "https://linkedin.com/in/taylor",
        },
        headline: "Software Engineer",
        summary: "Builds reliable applications",
      },
    );

    expect(profile).toMatchObject({
      full_name: "Taylor Example",
      email: "current@example.com",
      phone: "555-0100",
      location: "London",
      linkedin_url: "https://linkedin.com/in/taylor",
      headline: "Software Engineer",
      summary: "Builds reliable applications",
      portfolio_url: "",
      years_experience: null,
    });
  });

  describe("SetupWizard resume prefill", () => {
    it("uploads a PDF, parses it after AI setup, and prefills profile fields", async () => {
      api.getProfile.mockResolvedValue(null);
      api.getQABank.mockResolvedValue([]);
      api.getAccounts.mockResolvedValue([]);
      api.getSecretStatuses.mockResolvedValue([{ name: "groq", configured: true }]);
      api.uploadResume.mockResolvedValue({ id: 7 });
      api.saveProfile.mockImplementation(async (profile) => ({ ...profile, id: 1 }));
      api.createSearchConfig.mockResolvedValue({ id: 1 });
      api.saveSetting.mockResolvedValue({});
      api.parseResume.mockResolvedValue({
        resume_id: 7,
        content_text: "Resume text",
        parsed_data: {
          contact: { full_name: "Taylor Example", email: "taylor@example.com" },
          headline: "Software Engineer",
          summary: "Builds reliable applications",
        },
      });

      const queryClient = new QueryClient({
        defaultOptions: { queries: { retry: false } },
      });
      render(
        <QueryClientProvider client={queryClient}>
          <SetupWizard onComplete={vi.fn()} />
        </QueryClientProvider>,
      );

      const resumeInput = document.querySelector('input[type="file"]');
      if (!(resumeInput instanceof HTMLInputElement)) {
        throw new Error("Resume upload input was not rendered.");
      }
      fireEvent.change(resumeInput, {
        target: { files: [new File(["pdf"], "resume.pdf", { type: "application/pdf" })] },
      });
      fireEvent.click(screen.getByRole("button", { name: "Continue" }));

      await screen.findByText("Step 2 of 6");
      expect(api.uploadResume).toHaveBeenCalledOnce();
      fireEvent.click(screen.getByRole("button", { name: "Continue" }));

      await screen.findByText("Step 3 of 6");
      await waitFor(() => expect(api.parseResume).toHaveBeenCalledWith(7));
      expect(screen.getByDisplayValue("Taylor Example")).toBeTruthy();
      expect(screen.getByDisplayValue("taylor@example.com")).toBeTruthy();
      expect(screen.getByDisplayValue("Software Engineer")).toBeTruthy();

      fireEvent.click(screen.getByRole("button", { name: "Continue" }));
      await screen.findByText("Step 4 of 6");
      fireEvent.click(screen.getByRole("button", { name: "Continue" }));
      await screen.findByText("Step 5 of 6");
      fireEvent.click(screen.getByRole("button", { name: "Continue" }));
      await screen.findByText("Step 6 of 6");
      fireEvent.change(screen.getByPlaceholderText("e.g. product designer, UX research"), {
        target: { value: "Software Engineer" },
      });
      fireEvent.click(screen.getByRole("button", { name: "Finish setup" }));

      await waitFor(() =>
        expect(api.createSearchConfig).toHaveBeenCalledWith(
          expect.objectContaining({
            enabled: true,
            platform: "linkedin",
            keywords: ["Software Engineer"],
          }),
        ),
      );
    });
  });

  it("ignores invalid parsed shapes rather than inventing profile values", () => {
    expect(mapResumeToProfile(emptyProfile, { contact: "not an object" })).toEqual(
      emptyProfile,
    );
  });
});
