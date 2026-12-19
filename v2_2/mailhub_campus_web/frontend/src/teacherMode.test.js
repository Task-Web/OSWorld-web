import { afterEach, describe, expect, it, vi } from "vitest";

afterEach(() => { vi.unstubAllEnvs(); vi.resetModules(); });
describe("teacher mode", () => {
  it.each([[undefined, undefined, false], ["1", undefined, false], ["1", "0", false], ["1", "1", true]])(
    "companion=%s teacher=%s enables teacher behavior: %s", async (companion, teacher, enabled) => {
      vi.stubEnv("VITE_COMPANION_MODE", companion);
      vi.stubEnv("VITE_TEACHER_MODE", teacher);
      vi.resetModules();
      expect((await import("./teacherMode")).TEACHER_MODE).toBe(enabled);
    }
  );
});
