import { beforeEach, describe, expect, it } from "vitest";
import { createStateStore } from "./state-store";
import { MemoryStorage } from "./storage/memory-storage";
import type { DefaultStateData, UserState } from "./types";
import { DEVELOPER_TOOLS_OPEN_FIELD } from "./types";

function makeLegacyState(
  data: Record<string, unknown>
): UserState<DefaultStateData> {
  const now = "2024-04-01T12:00:00.000Z";
  return {
    meta: {
      created_at: now,
      updated_at: now,
      version: 1,
      type: "unrestricted",
    },
    data: data as DefaultStateData,
    note: null,
  };
}

describe("state store developer tools flag", () => {
  let storage: MemoryStorage<DefaultStateData>;
  let store: ReturnType<typeof createStateStore<DefaultStateData>>;

  beforeEach(async () => {
    storage = new MemoryStorage<DefaultStateData>();
    await storage.clear();
    store = createStateStore<DefaultStateData>(storage);
  });

  it("adds a false developer tools flag to new default states", async () => {
    const state = await store.getState("new-user");

    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
  });

  it("migrates existing states that do not have the flag", async () => {
    await storage.set(
      "legacy-user",
      makeLegacyState({ uploads: [], custom: "kept" })
    );

    const state = await store.getState("legacy-user");
    const storedState = await storage.get("legacy-user");

    expect(state.data.custom).toBe("kept");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
    expect(storedState?.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
  });

  it("adds a false developer tools flag on first replace when omitted", async () => {
    const state = await store.replaceState("replace-new-user", {
      data: {
        custom: "kept",
      },
    });

    expect(state.data.custom).toBe("kept");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
  });

  it("keeps the developer tools flag on replace when omitted after normalization", async () => {
    await store.markDeveloperToolsOpen("replace-user");

    const state = await store.replaceState("replace-user", {
      data: {
        custom: "kept",
      },
    });

    expect(state.data.custom).toBe("kept");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(true);
  });

  it("allows replace payloads to explicitly overwrite the developer tools flag", async () => {
    await store.markDeveloperToolsOpen("replace-explicit-user");

    const state = await store.replaceState("replace-explicit-user", {
      data: {
        [DEVELOPER_TOOLS_OPEN_FIELD]: false,
        custom: "kept",
      },
    });

    expect(state.data.custom).toBe("kept");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
  });

  it("keeps the developer tools flag on patch when omitted after normalization", async () => {
    await store.markDeveloperToolsOpen("patch-user");

    const state = await store.patchState("patch-user", {
      custom: "patched",
    });

    expect(state.data.custom).toBe("patched");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(true);
  });

  it("allows patch payloads to explicitly overwrite the developer tools flag", async () => {
    await store.markDeveloperToolsOpen("patch-explicit-user");

    const state = await store.patchState("patch-explicit-user", {
      [DEVELOPER_TOOLS_OPEN_FIELD]: false,
      custom: "patched",
    });

    expect(state.data.custom).toBe("patched");
    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(false);
  });

  it("marks developer tools as open through the dedicated signal", async () => {
    const state = await store.markDeveloperToolsOpen("marked-user");

    expect(state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(true);
  });
});
