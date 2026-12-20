import { beforeEach, describe, expect, it } from "vitest";
import { NextRequest } from "next/server";
import { stateStore } from "@/lib/state-store";
import { DEVELOPER_TOOLS_OPEN_FIELD } from "@/lib/types";
import { POST } from "./route";

function buildRequest(path: string) {
  return new NextRequest(`http://localhost${path}`, {
    method: "POST",
  });
}

describe("POST /api/state/developer-tools", () => {
  beforeEach(async () => {
    await stateStore.getStorage().clear?.();
  });

  it("marks the cookie-scoped state and returns the user cookie", async () => {
    const response = await POST(
      buildRequest("/api/state/developer-tools?cookie=devtools-route-user")
    );
    const body = await response.json();

    expect(response.status).toBe(200);
    expect(response.headers.get("set-cookie")).toContain(
      "user_id=devtools-route-user"
    );
    expect(body.user_id).toBe("devtools-route-user");
    expect(body.state.data[DEVELOPER_TOOLS_OPEN_FIELD]).toBe(true);
  });
});
