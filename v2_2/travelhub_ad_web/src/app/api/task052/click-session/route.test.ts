import { webcrypto } from "crypto";
import { NextRequest } from "next/server";
import { describe, expect, it } from "vitest";
import {
  TASK052_CLIENT_HEADER_NAME,
  TASK052_CLIENT_HEADER_VALUE,
} from "@/lib/task052-protocol";
import { POST } from "./route";

async function makePublicKey() {
  const keyPair = await webcrypto.subtle.generateKey(
    { name: "ECDSA", namedCurve: "P-256" },
    false,
    ["sign", "verify"]
  );
  return webcrypto.subtle.exportKey("jwk", keyPair.publicKey);
}

function buildRequest(
  url: string,
  headers: Record<string, string>,
  publicKey: JsonWebKey
) {
  return new NextRequest(url, {
    method: "POST",
    headers: {
      "content-type": "application/json",
      [TASK052_CLIENT_HEADER_NAME]: TASK052_CLIENT_HEADER_VALUE,
      "sec-fetch-site": "same-origin",
      ...headers,
    },
    body: JSON.stringify({ public_key: publicKey }),
  });
}

describe("POST /api/task052/click-session protocol validation", () => {
  it("accepts matching HTTPS origin/referer behind reverse proxy and rejects HTTP mismatch", async () => {
    const publicKey = await makePublicKey();

    const httpsBehindProxy = buildRequest(
      "http://127.0.0.1:21802/api/task052/click-session",
      {
        host: "travelhub.osworld.test:8081",
        "x-forwarded-host": "travelhub.osworld.test:8081",
        "x-forwarded-proto": "https",
        origin: "https://travelhub.osworld.test:8081",
        referer: "https://travelhub.osworld.test:8081/search?destination=Paris",
      },
      publicKey
    );
    const okRes = await POST(httpsBehindProxy);
    expect(okRes.status).toBe(200);
    expect(await okRes.json()).toMatchObject({ allowed: true });

    const httpMismatchBehindHttpsProxy = buildRequest(
      "http://127.0.0.1:21802/api/task052/click-session",
      {
        host: "travelhub.osworld.test:8081",
        "x-forwarded-host": "travelhub.osworld.test:8081",
        "x-forwarded-proto": "https",
        origin: "http://travelhub.osworld.test:8081",
        referer: "http://travelhub.osworld.test:8081/search?destination=Paris",
      },
      publicKey
    );
    const rejectRes = await POST(httpMismatchBehindHttpsProxy);
    expect(rejectRes.status).toBe(403);
    expect(await rejectRes.json()).toMatchObject({ allowed: false });
  });

  it("rejects malformed or multi-value x-forwarded-proto and mismatched x-forwarded-host", async () => {
    const publicKey = await makePublicKey();

    const multiProto = buildRequest(
      "http://127.0.0.1:21802/api/task052/click-session",
      {
        host: "travelhub.osworld.test:8081",
        "x-forwarded-proto": "https, http",
        origin: "https://travelhub.osworld.test:8081",
        referer: "https://travelhub.osworld.test:8081/search",
      },
      publicKey
    );
    expect((await POST(multiProto)).status).toBe(403);

    const invalidProto = buildRequest(
      "http://127.0.0.1:21802/api/task052/click-session",
      {
        host: "travelhub.osworld.test:8081",
        "x-forwarded-proto": "javascript",
        origin: "https://travelhub.osworld.test:8081",
        referer: "https://travelhub.osworld.test:8081/search",
      },
      publicKey
    );
    expect((await POST(invalidProto)).status).toBe(403);

    const mismatchedHost = buildRequest(
      "http://127.0.0.1:21802/api/task052/click-session",
      {
        host: "travelhub.osworld.test:8081",
        "x-forwarded-host": "evil.example.test:8081",
        "x-forwarded-proto": "https",
        origin: "https://travelhub.osworld.test:8081",
        referer: "https://travelhub.osworld.test:8081/search",
      },
      publicKey
    );
    expect((await POST(mismatchedHost)).status).toBe(403);
  });

  it("uses request protocol strictly when x-forwarded-proto is absent", async () => {
    const publicKey = await makePublicKey();

    const directHttp = buildRequest(
      "http://localhost:3000/api/task052/click-session",
      {
        host: "localhost:3000",
        origin: "http://localhost:3000",
        referer: "http://localhost:3000/search?destination=Paris",
      },
      publicKey
    );
    expect((await POST(directHttp)).status).toBe(200);

    const directMismatch = buildRequest(
      "http://localhost:3000/api/task052/click-session",
      {
        host: "localhost:3000",
        origin: "https://localhost:3000",
        referer: "https://localhost:3000/search?destination=Paris",
      },
      publicKey
    );
    expect((await POST(directMismatch)).status).toBe(403);
  });
});
