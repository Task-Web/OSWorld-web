import React from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { cleanup, render, waitFor } from "@testing-library/react";
import DeveloperToolsMonitor from "./DeveloperToolsMonitor";

const mockDispose = vi.fn();
let capturedOptions: Record<string, unknown> | null = null;

const mockDisableDevtool = Object.assign(
  vi.fn((options: Record<string, unknown>) => {
    capturedOptions = options;
    return { success: true, reason: "", dispose: mockDispose };
  }),
  {
    DetectorType: {
      Unknown: -1,
      RegToString: 0,
      DefineId: 1,
      Size: 2,
      DateToString: 3,
      FuncToString: 4,
      Debugger: 5,
      Performance: 6,
      DebugLib: 7,
    },
  }
);

vi.mock("disable-devtool", () => ({
  default: mockDisableDevtool,
}));

function triggerDevtoolOpen() {
  const cb = capturedOptions?.ondevtoolopen;
  if (typeof cb !== "function") {
    throw new Error("ondevtoolopen callback was not registered");
  }
  cb();
}

describe("DeveloperToolsMonitor", () => {
  beforeEach(() => {
    capturedOptions = null;
    mockDispose.mockReset();
    mockDisableDevtool.mockClear();
  });

  afterEach(() => {
    cleanup();
    vi.useRealTimers();
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("keeps polling until server confirms receipt and retries after network rejection", async () => {
    let now = 1_700_000_000_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);

    const fetchMock = vi
      .fn()
      .mockRejectedValueOnce(new TypeError("Failed to fetch"))
      .mockResolvedValueOnce({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    render(<DeveloperToolsMonitor />);

    await waitFor(() => {
      expect(mockDisableDevtool).toHaveBeenCalledTimes(1);
    });

    expect(capturedOptions?.clearIntervalWhenDevOpenTrigger).toBe(false);
    expect(capturedOptions?.detectors).toEqual([0, 1, 2, 3, 4, 5, 7]);

    // First detection fails with a network rejection.
    triggerDevtoolOpen();
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });
    // Flush promise chain (.catch/.finally)
    await Promise.resolve();
    await Promise.resolve();

    expect(mockDispose).not.toHaveBeenCalled();

    // Advance past REPORT_INTERVAL_MS and fire next polling trigger -> retries and succeeds.
    now += 2500;
    triggerDevtoolOpen();

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(mockDispose).toHaveBeenCalledTimes(1);
    });

    expect(fetchMock).toHaveBeenNthCalledWith(
      2,
      "/api/integrity/developer-tools",
      expect.objectContaining({
        method: "POST",
        credentials: "include",
        keepalive: true,
      })
    );

    // Further triggers after server confirmation should not send duplicate reports.
    now += 5000;
    triggerDevtoolOpen();
    await Promise.resolve();
    expect(fetchMock).toHaveBeenCalledTimes(2);
  });

  it("retries after HTTP 500 response without stopping polling early", async () => {
    let now = 1_700_000_010_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 500 })
      .mockResolvedValueOnce({ ok: true, status: 200 });
    vi.stubGlobal("fetch", fetchMock);

    render(<DeveloperToolsMonitor />);

    await waitFor(() => {
      expect(mockDisableDevtool).toHaveBeenCalledTimes(1);
    });

    triggerDevtoolOpen();
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });
    await Promise.resolve();
    await Promise.resolve();

    expect(mockDispose).not.toHaveBeenCalled();

    now += 2500;
    triggerDevtoolOpen();

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(2);
      expect(mockDispose).toHaveBeenCalledTimes(1);
    });
  });

  it("resumes reporting after pagehide followed by bfcache pageshow restore", async () => {
    let now = 1_700_000_020_000;
    vi.spyOn(Date, "now").mockImplementation(() => now);

    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    render(<DeveloperToolsMonitor />);

    await waitFor(() => {
      expect(mockDisableDevtool).toHaveBeenCalledTimes(1);
    });

    // While unloading/hiding, suppress reporting.
    window.dispatchEvent(new Event("pagehide"));
    triggerDevtoolOpen();
    expect(fetchMock).not.toHaveBeenCalled();

    // Browser restores the page from bfcache -> pageshow resets isUnloading.
    const pageShow = new Event("pageshow");
    Object.defineProperty(pageShow, "persisted", { value: true });
    window.dispatchEvent(pageShow);

    now += 2500;
    triggerDevtoolOpen();

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(mockDispose).toHaveBeenCalledTimes(1);
    });
  });

  it("recovers reporting after a canceled beforeunload via fallback timer", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2027-05-14T10:00:00Z"));

    const fetchMock = vi.fn().mockResolvedValue({ ok: true });
    vi.stubGlobal("fetch", fetchMock);

    render(<DeveloperToolsMonitor />);

    await vi.waitFor(() => {
      expect(mockDisableDevtool).toHaveBeenCalledTimes(1);
    });

    // Navigation starts and is then canceled by user/browser.
    window.dispatchEvent(new Event("beforeunload"));
    triggerDevtoolOpen();
    expect(fetchMock).not.toHaveBeenCalled();

    // After fallback reset timer elapses, isUnloading resets to false.
    vi.advanceTimersByTime(1600);
    triggerDevtoolOpen();

    await vi.waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
      expect(mockDispose).toHaveBeenCalledTimes(1);
    });
  });

  it("automatically retries a failed POST via internal timer without requiring a second detector signal", async () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date("2027-05-14T11:00:00Z"));

    const fetchMock = vi
      .fn()
      .mockResolvedValueOnce({ ok: false, status: 500 })
      .mockRejectedValueOnce(new TypeError("Transient network error"))
      .mockResolvedValueOnce({ ok: true, status: 200 });
    vi.stubGlobal("fetch", fetchMock);

    render(<DeveloperToolsMonitor />);

    await vi.waitFor(() => {
      expect(mockDisableDevtool).toHaveBeenCalledTimes(1);
    });

    // Fire detector ONCE only.
    triggerDevtoolOpen();

    await vi.waitFor(() => {
      expect(fetchMock).toHaveBeenCalledTimes(1);
    });

    // Advance timer without calling triggerDevtoolOpen() again -> automatic retry #1 (fails network).
    await vi.advanceTimersByTimeAsync(2100);
    expect(fetchMock).toHaveBeenCalledTimes(2);
    expect(mockDispose).not.toHaveBeenCalled();

    // Advance timer again without calling triggerDevtoolOpen() -> automatic retry #2 (succeeds!).
    await vi.advanceTimersByTimeAsync(2100);
    expect(fetchMock).toHaveBeenCalledTimes(3);
    expect(mockDispose).toHaveBeenCalledTimes(1);

    // No further retries once confirmed.
    await vi.advanceTimersByTimeAsync(6000);
    expect(fetchMock).toHaveBeenCalledTimes(3);
  });
});
