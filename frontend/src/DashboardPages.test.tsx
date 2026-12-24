import { fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { beforeEach, describe, expect, it, vi } from "vitest";

import { JobsPage } from "./DashboardPages";

const api = vi.hoisted(() => ({
  controlSearchRun: vi.fn(),
  createApplication: vi.fn(),
  createManualApplication: vi.fn(),
  downloadApplicationsCsv: vi.fn(),
  getApplications: vi.fn(),
  getApplicationScreenshot: vi.fn(),
  getJobs: vi.fn(),
  getPendingActions: vi.fn(),
  getSearchConfigs: vi.fn(),
  getSearchRuns: vi.fn(),
  getRunLogs: vi.fn(),
  getResumes: vi.fn(),
  getTailoredResumes: vi.fn(),
  downloadResume: vi.fn(),
  downloadTailoredResume: vi.fn(),
  startApplicationForm: vi.fn(),
  startSearchRun: vi.fn(),
  updateApplication: vi.fn(),
}));

vi.mock("./api", () => api);

describe("JobsPage search setup", () => {
  beforeEach(() => {
    api.getJobs.mockResolvedValue([]);
    api.getSearchConfigs.mockResolvedValue([
      {
        id: 1,
        name: "My first search",
        enabled: false,
        platform: "manual",
        keywords: ["engineer"],
        locations: [],
        job_titles: [],
        filters: {},
      },
    ]);
    api.getSearchRuns.mockResolvedValue([]);
  });

  it("directs users with only a legacy draft to Search settings", async () => {
    const onSearchSettings = vi.fn();
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false } },
    });
    render(
      <QueryClientProvider client={queryClient}>
        <JobsPage onManualApply={vi.fn()} onSearchSettings={onSearchSettings} />
      </QueryClientProvider>,
    );

    fireEvent.click(
      await screen.findByRole("button", { name: "Open Search settings" }),
    );
    expect(onSearchSettings).toHaveBeenCalledOnce();
  });
});
