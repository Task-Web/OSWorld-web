import { render, screen, within, fireEvent } from "@testing-library/react";
import { ChakraProvider } from "@chakra-ui/react";
import { afterEach, expect, it, vi } from "vitest";
import CorporatePayments from "../pages/CorporatePayments";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.unstubAllEnvs();
});

it("shows instructed, recipient and payer amounts separately after settlement", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({
      ok: true,
      json: async () => ({
        accounts: [],
        corporate: {
          payments: {
            "wire-1": {
              id: "wire-1",
              amount: "200.00",
              currency: "GBP",
              recipient_amount: "175.00",
              debit_amount: "205.00",
              fee: "5.00",
              status: "Settled",
            },
          },
        },
      }),
    })),
  );
  render(
    <ChakraProvider>
      <CorporatePayments />
    </ChakraProvider>,
  );
  const row = (await screen.findByText("wire-1")).closest("tr");
  for (const value of [
    "200.00",
    "175.00",
    "205.00",
    "5.00",
    "GBP",
    "Settled",
  ]) {
    expect(within(row).getByText(value)).toBeInTheDocument();
  }
  expect(
    screen.getAllByRole("columnheader", { name: "Recipient amount" }),
  ).toHaveLength(2);
});

it("formats nested references and preserves timestamp offsets and precision", async () => {
  const reference = {
    family: "N02",
    business_key: "NS-DE:N02:DEPOSIT:1",
    context: { context_version: 3, selection: null },
    recipient_account: "<script>recipient</script>",
    network: null,
  };
  const expiry = "2026-10-31T23:59:59.123456+01:00";
  const record = {
    accounts: [],
    corporate: {
      now: "2026-10-02T08:00:00+02:00",
      obligations: {
        invoice: {
          id: "invoice",
          reference,
          amount: "10000.00",
          payable: false,
        },
      },
      quotes: {
        wire: {
          id: "wire",
          obligation_id: "invoice",
          debit_amount: "10000.00",
          duration_minutes: 0,
          expires_at: expiry,
          ready: true,
        },
      },
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => record })),
  );
  render(
    <ChakraProvider>
      <CorporatePayments />
    </ChakraProvider>,
  );
  const row = (
    await screen.findAllByText("invoice", { selector: "td" })
  )[0].closest("tr");
  expect(within(row).getByText("Payment reference")).toBeInTheDocument();
  expect(within(row).getByText(reference.business_key)).toBeInTheDocument();
  expect(within(row).getByText("Context version")).toBeInTheDocument();
  expect(within(row).getByText("3")).toBeInTheDocument();
  expect(
    within(row).getByText("<script>recipient</script>"),
  ).toBeInTheDocument();
  expect(within(row).getByText("No")).toBeInTheDocument();
  expect(
    within(row).queryByText(JSON.stringify(reference)),
  ).not.toBeInTheDocument();
  expect(
    screen.getByText("31 Oct 2026, 23:59:59.123456 (UTC+01:00)"),
  ).toHaveAttribute("datetime", expiry);
  expect(
    screen.getByText("2 Oct 2026, 08:00:00 (UTC+02:00)"),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("columnheader", { name: "Duration (minutes)" }),
  ).toBeInTheDocument();
  expect(screen.getByText("0", { selector: "td" })).toBeInTheDocument();
  expect(record.corporate.obligations.invoice.reference).toEqual(reference);
});

it("retains unknown reference fields and leaves unparseable dates visible", async () => {
  vi.stubEnv("TZ", "America/Los_Angeles");
  const data = {
    accounts: [],
    corporate: {
      now: "2026-10-02T06:00:00Z",
      obligations: {
        extra: {
          id: "extra",
          reference: {
            external_receipts: ["R-1", "R-2"],
            custom_flag: false,
            custom_total: 0,
            note: "Original reference",
          },
        },
      },
      quotes: {
        draft: {
          id: "draft",
          expires_at: "Awaiting confirmation",
          duration_minutes: "45.125",
        },
      },
    },
  };
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => ({ ok: true, json: async () => data })),
  );
  render(
    <ChakraProvider>
      <CorporatePayments />
    </ChakraProvider>,
  );
  expect(await screen.findByText("External receipts")).toBeInTheDocument();
  for (const text of [
    "R-1",
    "R-2",
    "Original reference",
    "No",
    "0",
    "45.125",
    "Awaiting confirmation",
    "2 Oct 2026, 06:00:00 (UTC)",
  ]) {
    expect(screen.getByText(text)).toBeInTheDocument();
  }
});

function actionFixture(result, ok = true) {
  const data = {
    accounts: [],
    corporate: {
      now: "2026-10-02T08:00:00+02:00",
      obligations: { invoice: { id: "invoice", beneficiary: "Supplier" } },
      quotes: { wire: { id: "wire", obligation_id: "invoice" } },
      facilities: { credit: { id: "credit" } },
      proposals: {
        approved: {
          id: "approved",
          kind: "Payment",
          status: "Approved",
          version: 1,
        },
      },
    },
  };
  const fetch = vi.fn(async (_url, options) => ({
    ok: options.method === "POST" ? ok : true,
    json: async () => (options.method === "POST" ? result : data),
  }));
  vi.stubGlobal("fetch", fetch);
  render(
    <ChakraProvider>
      <CorporatePayments />
    </ChakraProvider>,
  );
  return fetch;
}

it("confirms pending proposals without response JSON or a settlement claim", async () => {
  const fetch = actionFixture({
    id: "proposal-71",
    status: "Pending",
    context: { version: 3 },
    created_at: "2026-10-02T08:00:00+02:00",
  });
  fireEvent.change(await screen.findByLabelText("Obligation"), {
    target: { value: "invoice" },
  });
  fireEvent.change(screen.getByLabelText("Quote"), {
    target: { value: "wire" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Create proposal" }));
  await screen.findByText(
    "Payment proposal proposal-71 created. Status: Pending.",
  );
  expect(screen.getByRole("status").textContent).not.toMatch(
    /[{}]|2026-|Settled/,
  );
  const post = fetch.mock.calls.find(
    ([, options]) => options.method === "POST",
  );
  expect(JSON.parse(post[1].body)).toEqual({
    obligation_id: "invoice",
    quote_id: "wire",
  });
});

it.each(["Submitted", "Settled"])(
  "reports actual %s execution status",
  async (status) => {
    const fetch = actionFixture({
      id: "payment-71",
      status,
      bank_id: "ledger-71",
    });
    fireEvent.click(
      await screen.findByRole("button", {
        name: "Execute approved instruction",
      }),
    );
    await screen.findByText(
      `Payment instruction payment-71 processed. Status: ${status}.`,
    );
    if (status === "Submitted")
      expect(screen.getByRole("status")).not.toHaveTextContent("Settled");
    const post = fetch.mock.calls.find(
      ([, options]) => options.method === "POST",
    );
    expect(JSON.parse(post[1].body)).toEqual({ proposal_id: "approved" });
  },
);

it("distinguishes financing requests from settled drawdowns", async () => {
  actionFixture({ id: "finance-71", kind: "Financing", status: "Pending" });
  const form = (
    await screen.findByRole("button", { name: "Request financing" })
  ).closest("form");
  fireEvent.change(within(form).getByRole("combobox"), {
    target: { value: "credit" },
  });
  fireEvent.change(screen.getByLabelText("Draw amount"), {
    target: { value: "100" },
  });
  fireEvent.change(screen.getByLabelText("Reason"), {
    target: { value: "Working capital" },
  });
  fireEvent.submit(form);
  await screen.findByText(
    "Financing request finance-71 submitted. Status: Pending.",
  );
  expect(screen.getByRole("status")).not.toHaveTextContent("Settled");
});

it("identifies executed financing instructions", async () => {
  actionFixture({ id: "finance-71", kind: "Financing", status: "Settled" });
  fireEvent.click(
    await screen.findByRole("button", { name: "Execute approved instruction" }),
  );
  await screen.findByText(
    "Financing instruction finance-71 processed. Status: Settled.",
  );
});

it("preserves rejected instructions as errors", async () => {
  actionFixture({ detail: "Payment needs independent approval" }, false);
  fireEvent.click(
    await screen.findByRole("button", { name: "Execute approved instruction" }),
  );
  await screen.findByText("Payment needs independent approval");
  expect(screen.getByRole("status").textContent).not.toMatch(
    /processed|created|Settled/,
  );
});
