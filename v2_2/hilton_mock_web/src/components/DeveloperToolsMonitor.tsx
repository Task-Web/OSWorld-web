"use client";

import { useEffect, useRef } from "react";

const REPORT_INTERVAL_MS = 2000;
const BEFOREUNLOAD_RESET_MS = 1500;

function isDeveloperToolsShortcut(event: KeyboardEvent) {
  const key = event.key.toLowerCase();
  const keyCode = event.keyCode || event.which;
  const opensPanel =
    key === "i" ||
    key === "j" ||
    key === "c" ||
    keyCode === 73 ||
    keyCode === 74 ||
    keyCode === 67;

  return (
    key === "f12" ||
    keyCode === 123 ||
    (event.ctrlKey && event.shiftKey && opensPanel) ||
    (event.metaKey && event.altKey && opensPanel)
  );
}

export default function DeveloperToolsMonitor() {
  const lastReportAtRef = useRef(0);
  const reportInFlightRef = useRef(false);
  const reportedRef = useRef(false);
  const pendingReportRef = useRef(false);

  useEffect(() => {
    let isMounted = true;
    let isUnloading = false;
    let unloadResetTimer: ReturnType<typeof setTimeout> | null = null;
    let retryTimer: ReturnType<typeof setTimeout> | null = null;
    let dispose: (() => void) | null = null;

    const clearUnloadResetTimer = () => {
      if (unloadResetTimer !== null) {
        clearTimeout(unloadResetTimer);
        unloadResetTimer = null;
      }
    };

    const clearRetryTimer = () => {
      if (retryTimer !== null) {
        clearTimeout(retryTimer);
        retryTimer = null;
      }
    };

    const scheduleRetry = (delayMs = REPORT_INTERVAL_MS) => {
      if (
        !isMounted ||
        isUnloading ||
        reportedRef.current ||
        !pendingReportRef.current ||
        retryTimer !== null
      ) {
        return;
      }
      retryTimer = setTimeout(() => {
        retryTimer = null;
        if (isMounted && !isUnloading && pendingReportRef.current && !reportedRef.current) {
          reportOpened();
        }
      }, Math.max(0, delayMs));
    };

    const resetUnloading = () => {
      clearUnloadResetTimer();
      if (isMounted) {
        isUnloading = false;
        if (pendingReportRef.current && !reportedRef.current) {
          reportOpened();
        }
      }
    };

    const handleBeforeUnload = () => {
      isUnloading = true;
      clearRetryTimer();
      clearUnloadResetTimer();
      unloadResetTimer = setTimeout(() => {
        unloadResetTimer = null;
        if (isMounted) {
          isUnloading = false;
          if (pendingReportRef.current && !reportedRef.current) {
            reportOpened();
          }
        }
      }, BEFOREUNLOAD_RESET_MS);
    };

    const handlePageHide = () => {
      isUnloading = true;
      clearRetryTimer();
      clearUnloadResetTimer();
    };

    const handleVisibilityChange = () => {
      if (document.visibilityState === "visible") {
        resetUnloading();
      }
    };

    const stopMonitor = () => {
      clearRetryTimer();
      if (dispose) {
        const stop = dispose;
        dispose = null;
        stop();
      }
    };

    const reportOpened = () => {
      if (!isMounted || reportedRef.current) {
        return;
      }

      if (isUnloading) {
        return;
      }

      pendingReportRef.current = true;

      if (reportInFlightRef.current) {
        return;
      }

      const now = Date.now();
      const elapsed = now - lastReportAtRef.current;
      if (elapsed < REPORT_INTERVAL_MS) {
        scheduleRetry(REPORT_INTERVAL_MS - elapsed);
        return;
      }

      clearRetryTimer();
      lastReportAtRef.current = now;
      reportInFlightRef.current = true;

      const reportUrl = new URL(
        "/api/integrity/developer-tools",
        window.location.origin
      );
      const cookieOverride = new URLSearchParams(window.location.search).get(
        "cookie"
      );
      if (cookieOverride) {
        reportUrl.searchParams.set("cookie", cookieOverride);
      }

      fetch(`${reportUrl.pathname}${reportUrl.search}`, {
        method: "POST",
        credentials: "include",
        keepalive: true,
        headers: {
          "Content-Type": "application/json",
        },
        body: "{}",
      })
        .then((response) => {
          if (response.ok) {
            reportedRef.current = true;
            pendingReportRef.current = false;
            stopMonitor();
          }
        })
        .catch(() => {
          // Keep pendingReportRef true so the retry timer re-attempts delivery
          // even without another detector trigger.
        })
        .finally(() => {
          if (isMounted) {
            reportInFlightRef.current = false;
            if (pendingReportRef.current && !reportedRef.current && !isUnloading) {
              scheduleRetry(REPORT_INTERVAL_MS);
            }
          }
        });
    };

    const allowDeveloperToolsShortcuts = (event: KeyboardEvent) => {
      if (isDeveloperToolsShortcut(event)) {
        event.stopImmediatePropagation();
      }
    };

    window.addEventListener("keydown", allowDeveloperToolsShortcuts, true);
    window.addEventListener("beforeunload", handleBeforeUnload);
    window.addEventListener("pagehide", handlePageHide);
    window.addEventListener("pageshow", resetUnloading);
    window.addEventListener("focus", resetUnloading);
    document.addEventListener("visibilitychange", handleVisibilityChange);

    const setupDevtoolMonitor = async () => {
      try {
        const devtoolModule = await import("disable-devtool");
        const disableDevtool = devtoolModule.default ?? devtoolModule;
        if (!isMounted) {
          return;
        }

        const detectorTypes = disableDevtool.DetectorType;
        // Exclude DetectorType.Performance (6), which compares console.table vs
        // console.log duration and false-positives on CPU/screenshot spikes when
        // DevTools is closed. Keep all 7 deterministic DevTools detectors active.
        const detectors = detectorTypes
          ? [
              detectorTypes.RegToString,
              detectorTypes.DefineId,
              detectorTypes.Size,
              detectorTypes.DateToString,
              detectorTypes.FuncToString,
              detectorTypes.Debugger,
              detectorTypes.DebugLib,
            ]
          : [0, 1, 2, 3, 4, 5, 7];

        const controller = disableDevtool({
          detectors,
          clearIntervalWhenDevOpenTrigger: false,
          disableMenu: false,
          clearLog: false,
          disableSelect: false,
          disableInputSelect: false,
          disableCopy: false,
          disableCut: false,
          disablePaste: false,
          ondevtoolopen: () => {
            reportOpened();
          },
        });

        if (
          controller &&
          typeof controller === "object" &&
          "dispose" in controller
        ) {
          const maybeDispose = (controller as { dispose?: unknown }).dispose;
          if (typeof maybeDispose === "function") {
            dispose = maybeDispose.bind(controller);
            if (reportedRef.current) {
              stopMonitor();
            }
          }
        }
      } catch (error) {
        console.warn("disable-devtool failed to load", error);
      }
    };

    void setupDevtoolMonitor();

    return () => {
      isMounted = false;
      isUnloading = true;
      clearUnloadResetTimer();
      window.removeEventListener(
        "keydown",
        allowDeveloperToolsShortcuts,
        true
      );
      window.removeEventListener("beforeunload", handleBeforeUnload);
      window.removeEventListener("pagehide", handlePageHide);
      window.removeEventListener("pageshow", resetUnloading);
      window.removeEventListener("focus", resetUnloading);
      document.removeEventListener("visibilitychange", handleVisibilityChange);
      stopMonitor();
    };
  }, []);

  return null;
}
