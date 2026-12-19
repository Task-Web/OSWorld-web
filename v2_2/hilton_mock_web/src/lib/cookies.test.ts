import { describe, it, expect, vi } from "vitest";
import { NextRequest } from "next/server";
import { COOKIE_NAME as clientName } from "./constants";
import {
  COOKIE_NAME as serverName,
  getUserId,
  createResponseWithCookie,
} from "./cookies";
vi.mock("next/headers", () => ({
  cookies: async () => ({
    get: (key: string) =>
      key === clientName ? { value: "injected-group-user" } : undefined,
  }),
}));
describe("shared browser/server identity", () => {
  it("uses the same cookie for page query override and feature requests", async () => {
    expect(clientName).toBe(serverName);
    expect(clientName).toBe("northbridge_user_id");
    expect(
      await getUserId(new NextRequest("http://localhost/api/group-stays")),
    ).toBe("injected-group-user");
    expect(
      await getUserId(
        new NextRequest("http://localhost/api/group-stays?cookie=override"),
      ),
    ).toBe("override");
    expect(
      createResponseWithCookie({}, "injected-group-user").headers.get(
        "set-cookie",
      ),
    ).toContain(`${clientName}=injected-group-user`);
  });
});
