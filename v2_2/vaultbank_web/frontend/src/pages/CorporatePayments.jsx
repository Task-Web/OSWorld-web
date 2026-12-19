import React, { useEffect, useState } from "react";
import {
  Box,
  Heading,
  Text,
  Button,
  Input,
  Select,
  Stack,
  Table,
  Thead,
  Tbody,
  Tr,
  Th,
  Td,
} from "@chakra-ui/react";
import { api } from "../apiClient";
import { workspaceRequestPath } from "../utils/workspaceIdentity";

const labels = {
  id: "ID",
  reference: "Reference details",
  beneficiary: "Beneficiary",
  amount: "Instructed amount",
  currency: "Payment currency",
  payable: "Payable",
  obligation_id: "Obligation",
  provider: "Provider",
  route: "Payment route",
  debit_amount: "Account debit",
  debit_currency: "Account currency",
  fee: "Fee",
  recipient_amount: "Recipient amount",
  duration_minutes: "Duration (minutes)",
  expires_at: "Quote expires",
  ready: "Ready",
  status: "Status",
  submitted_at: "Submitted",
  settles_at: "Expected settlement",
  settled_at: "Settled",
  bank_id: "Bank reference",
  family: "Transaction",
  purpose: "Payment purpose",
  business_key: "Payment reference",
  context: "Approval context",
  asset: "Asset",
  network: "Network",
  recipient_account: "Recipient account",
  entity: "Company",
  context_version: "Context version",
  selection: "Supplier selection",
};
const label = (key) =>
  labels[key] || key.replaceAll("_", " ").replace(/^./, (c) => c.toUpperCase());

function timestamp(value) {
  const text = String(value);
  const match = text.match(
    /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}(?::\d{2}(?:\.\d+)?)?)(Z|[+-]\d{2}:\d{2})?)?$/,
  );
  if (!match || !Number.isFinite(Date.parse(text))) return text;
  const [, year, month, day, time, offset] = match;
  const date = `${Number(day)} ${["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"][Number(month) - 1]} ${year}`;
  const zone =
    offset === "Z"
      ? "UTC"
      : offset
        ? `UTC${offset}`
        : "time zone not specified";
  return time ? `${date}, ${time} (${zone})` : date;
}

function referenceDetails(value) {
  if (value === null || value === undefined) return "Not specified";
  if (Array.isArray(value))
    return value.length ? (
      <Box as="ol" pl={4}>
        {value.map((item, i) => (
          <Box as="li" key={i}>
            {referenceDetails(item)}
          </Box>
        ))}
      </Box>
    ) : (
      "None"
    );
  if (typeof value === "object")
    return Object.keys(value).length ? (
      <Box
        as="dl"
        display="grid"
        gridTemplateColumns="minmax(90px, auto) minmax(0, 1fr)"
        columnGap={3}
        rowGap={1}
      >
        {Object.entries(value).map(([key, item]) => (
          <React.Fragment key={key}>
            <Text as="dt" fontSize="xs" color="gray.600" fontWeight="semibold">
              {label(key)}
            </Text>
            <Box as="dd" ml={0}>
              {item !== null && typeof item === "object" ? (
                <details>
                  <summary>View details</summary>
                  {referenceDetails(item)}
                </details>
              ) : (
                referenceDetails(item)
              )}
            </Box>
          </React.Fragment>
        ))}
      </Box>
    ) : (
      "None"
    );
  return typeof value === "boolean" ? (value ? "Yes" : "No") : String(value);
}

function cell(value, key) {
  if (value === null || value === undefined) return "Not specified";
  if (key.endsWith("_at"))
    return (
      <time dateTime={String(value)} title={String(value)}>
        {timestamp(value)}
      </time>
    );
  return referenceDetails(value);
}

function confirmation(action, result) {
  const reference = result.id ? ` ${result.id}` : "";
  const status = result.status ? ` Status: ${result.status}.` : "";
  if (action === "propose")
    return `Payment proposal${reference} created.${status}`;
  if (action === "request_financing")
    return `Financing request${reference} submitted.${status}`;
  const kind =
    result.kind === "Financing"
      ? "Financing instruction"
      : "Payment instruction";
  return `${kind}${reference} processed.${status}`;
}

export default function CorporatePayments() {
  const [data, setData] = useState(null),
    [notice, setNotice] = useState(""),
    [obligation, setObligation] = useState(""),
    [quote, setQuote] = useState("");
  async function request(path, body) {
    const r = await fetch(
      workspaceRequestPath(api.baseUrl + "/corporate" + path),
      {
        credentials: "include",
        method: body ? "POST" : "GET",
        headers: body ? { "Content-Type": "application/json" } : {},
        body: body ? JSON.stringify(body) : undefined,
      },
    );
    const value = await r.json();
    if (!r.ok) throw Error(value.detail);
    return value;
  }
  async function refresh() {
    try {
      setData(await request(""));
    } catch (e) {
      setNotice(e.message);
    }
  }
  async function act(action, body) {
    try {
      const result = await request("/" + action, body);
      setNotice(confirmation(action, result));
      await refresh();
    } catch (e) {
      setNotice(e.message);
    }
  }
  useEffect(() => {
    void refresh();
  }, []);
  if (!data)
    return (
      <Box p={8}>
        <Heading>Corporate payments</Heading>
        <Text role="status">{notice || "Loading…"}</Text>
      </Box>
    );
  const corp = data.corporate;
  const rows = (items, fields, headings = {}) => (
    <Box overflowX="auto">
      <Table size="sm">
        <Thead>
          <Tr>
            {fields.map((k) => (
              <Th key={k}>{headings[k] || label(k)}</Th>
            ))}
          </Tr>
        </Thead>
        <Tbody>
          {items.map((item, i) => (
            <Tr key={item.id || i}>
              {fields.map((k) => (
                <Td
                  key={k}
                  verticalAlign="top"
                  minW={
                    k === "reference"
                      ? "360px"
                      : ["id", "obligation_id"].includes(k)
                        ? "180px"
                        : undefined
                  }
                  maxW={k === "reference" ? "480px" : undefined}
                  overflowWrap="anywhere"
                >
                  {cell(item[k], k)}
                </Td>
              ))}
            </Tr>
          ))}
        </Tbody>
      </Table>
    </Box>
  );
  return (
    <Box p={8}>
      <Heading>Corporate payments</Heading>
      <Text>
        Business time:{" "}
        <time dateTime={corp.now} title={corp.now}>
          {timestamp(corp.now)}
        </time>
      </Text>
      <Text role="status">{notice}</Text>
      <Button onClick={refresh}>Refresh</Button>
      <Button
        ml={3}
        onClick={() => {
          const blob = new Blob([JSON.stringify(data.accounts, null, 2)], {
            type: "application/json",
          });
          const url = URL.createObjectURL(blob),
            link = document.createElement("a");
          link.href = url;
          link.download = "bank-ledger.json";
          link.click();
          URL.revokeObjectURL(url);
        }}
      >
        Download ledger
      </Button>
      <Stack gap={8} mt={6}>
        <Box>
          <Heading size="md">Obligations</Heading>
          {rows(Object.values(corp.obligations || {}), [
            "id",
            "reference",
            "beneficiary",
            "amount",
            "currency",
            "payable",
          ])}
        </Box>
        <Box>
          <Heading size="md">Quotes</Heading>
          {rows(
            Object.values(corp.quotes || {}),
            [
              "id",
              "obligation_id",
              "provider",
              "route",
              "debit_amount",
              "debit_currency",
              "fee",
              "recipient_amount",
              "duration_minutes",
              "expires_at",
              "ready",
            ],
            { id: "Quote reference", debit_amount: "Debit before fees" },
          )}
        </Box>
        <Box
          as="form"
          onSubmit={(e) => {
            e.preventDefault();
            void act("propose", { obligation_id: obligation, quote_id: quote });
          }}
        >
          <Heading size="md">Prepare payment</Heading>
          <Select
            aria-label="Obligation"
            value={obligation}
            onChange={(e) => {
              setObligation(e.target.value);
              setQuote("");
            }}
            required
          >
            <option value="">Select obligation</option>
            {Object.values(corp.obligations || {}).map((o) => (
              <option key={o.id} value={o.id}>
                {o.id} · {o.beneficiary}
              </option>
            ))}
          </Select>
          <Select
            aria-label="Quote"
            value={quote}
            onChange={(e) => setQuote(e.target.value)}
            required
          >
            <option value="">Select quote</option>
            {Object.values(corp.quotes || {})
              .filter((q) => q.obligation_id === obligation)
              .map((q) => (
                <option key={q.id}>{q.id}</option>
              ))}
          </Select>
          <Button type="submit">Create proposal</Button>
        </Box>
        <Box>
          <Heading size="md">Payment and financing proposals</Heading>
          {Object.values(corp.proposals || {}).map((p) => (
            <Box key={p.id} borderWidth="1px" p={4} my={3}>
              <Text>
                {p.id} · {p.kind} · {p.amount} {p.currency} · {p.status}
              </Text>
              <Text>
                {p.beneficiary} · version {p.version}
              </Text>
              <Button
                isDisabled={p.status !== "Approved"}
                onClick={() => act("execute", { proposal_id: p.id })}
              >
                Execute approved instruction
              </Button>
            </Box>
          ))}
        </Box>
        <Box
          as="form"
          onSubmit={(e) => {
            e.preventDefault();
            void act(
              "request_financing",
              Object.fromEntries(new FormData(e.currentTarget)),
            );
          }}
        >
          <Heading size="md">Financing request</Heading>
          <Select name="facility_id" required>
            <option value="">Select facility</option>
            {Object.values(corp.facilities || {}).map((f) => (
              <option key={f.id}>{f.id}</option>
            ))}
          </Select>
          <Input
            name="amount"
            aria-label="Draw amount"
            type="number"
            min="0.01"
            step="0.01"
            required
          />
          <Input name="reason" aria-label="Reason" required />
          <Button type="submit">Request financing</Button>
        </Box>
        <Box>
          <Heading size="md">Payment status</Heading>
          {rows(Object.values(corp.payments || {}), [
            "id",
            "obligation_id",
            "beneficiary",
            "amount",
            "currency",
            "recipient_amount",
            "debit_amount",
            "fee",
            "status",
            "submitted_at",
            "settles_at",
            "settled_at",
            "bank_id",
          ])}
        </Box>
      </Stack>
    </Box>
  );
}
