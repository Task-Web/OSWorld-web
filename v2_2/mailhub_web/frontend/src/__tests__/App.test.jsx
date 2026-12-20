import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import userEvent from "@testing-library/user-event";
import App from "../App";

const buildResponse = (data, status = 200) =>
  new Response(JSON.stringify(data), {
    status,
    headers: { "Content-Type": "application/json" },
  });

describe("App", () => {
  const mailPayload = {
    user_id: "test-user",
    mail: {
      user: {
        userId: "test",
        username: "Test User",
        email: "test@example.com",
        avatar: "https://picsum.photos/100/100?random=1",
      },
      emails: [
        {
          id: "e1",
          threadId: "t1",
          from: { name: "Alice", email: "alice@example.com", avatar: "" },
          to: [{ name: "Test User", email: "test@example.com" }],
          cc: [],
          bcc: [],
          subject: "Welcome to the demo",
          body: "Hello there",
          snippet: "Hello there",
          timestamp: "2024-01-01T00:00:00Z",
          read: false,
          starred: false,
          important: false,
          labels: [],
          category: "primary",
          folder: "inbox",
          attachments: [],
        },
      ],
      labels: [{ id: "l1", name: "Work", color: "#ef4444" }],
      drafts: [],
    },
  };

  beforeEach(() => {
    window.location.hash = "";
    globalThis.fetch = vi.fn(async () => buildResponse(mailPayload));
  });

  afterEach(() => {
    window.location.hash = "";
    vi.restoreAllMocks();
  });

  it("reopens and sends the persisted draft using the same ID", async () => {
    const user = userEvent.setup();
    const draft = { ...mailPayload.mail.emails[0], id: "draft1", folder: "drafts" };
    let sent;
    fetch.mockImplementation(async (url, options) => {
      if (url.endsWith("/send")) sent = JSON.parse(options.body);
      return buildResponse({ ...mailPayload, mail: { ...mailPayload.mail, emails: [draft] } });
    });
    window.location.hash = "/drafts";
    render(<App />);
    await user.click(await screen.findByText(draft.subject));
    expect(screen.getByRole("textbox", { name: "Subject" })).toHaveValue(draft.subject);
    expect(screen.getByRole("textbox", { name: "Message body" })).toHaveValue(draft.body);
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(sent).toMatchObject({ draft_id: "draft1", body: draft.body, to: "test@example.com" }));
  });

  it("renders the mailbox layout", async () => {
    render(<App />);
    expect(await screen.findByText("Compose")).toBeInTheDocument();
    expect(screen.getByPlaceholderText("Search mail")).toBeInTheDocument();
    expect(globalThis.fetch).toHaveBeenCalledWith(
      "http://localhost:8000/api/mail",
      expect.objectContaining({ credentials: "include" }),
    );
  });

  it("retains a failed message and sends the corrected envelope only once", async () => {
    const user = userEvent.setup();
    const attempts = [];
    fetch.mockImplementation(async (url, options) => {
      if (url.endsWith("/send")) {
        const data = JSON.parse(options.body);
        attempts.push(data);
        if (data.to === "xample.test") return buildResponse({ detail: "Invalid recipient in To" }, 422);
      }
      return buildResponse(mailPayload);
    });
    render(<App />);
    await user.click(await screen.findByText("Compose"));
    const to = screen.getByRole("textbox", { name: "To", exact: true });
    expect(to).toHaveFocus();
    await user.type(to, "xample.test");
    await user.type(screen.getByRole("textbox", { name: "Subject" }), "Quote");
    const body = screen.getByRole("textbox", { name: "Message body" });
    await user.type(body, "Can you quote this?");
    await user.click(screen.getByRole("button", { name: "Send" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Invalid recipient in To");
    expect(body).toHaveValue("Can you quote this?");
    await user.clear(to);
    await user.type(to, "Sam Lee <sam.lee@example.test>");
    await user.click(screen.getByRole("button", { name: "Send" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(attempts).toHaveLength(2);
    expect(attempts[1]).toMatchObject({ to: "Sam Lee <sam.lee@example.test>",
      subject: "Quote", body: "Can you quote this?" });
  });

  it("replies to the selected earlier message and retains the reply after a failed send", async () => {
    const user = userEvent.setup();
    const first = { ...mailPayload.mail.emails[0], read: true };
    const other = { ...first, id: "e2", timestamp: "2024-01-02T00:00:00Z",
      from: { name: "Bob", email: "bob@example.com" } };
    const mailbox = { ...mailPayload, mail: { ...mailPayload.mail, emails: [first, other] } };
    const attempts = [];
    fetch.mockImplementation(async (url, options) => {
      if (url.endsWith("/reply")) {
        attempts.push(JSON.parse(options.body));
        if (attempts.length === 1) return buildResponse({ detail: "Try again" }, 503);
      }
      return buildResponse(mailbox);
    });
    window.location.hash = "#/email/t1";
    render(<App />);
    await user.click(await screen.findByText("Alice"));
    await user.click(screen.getByRole("button", { name: "Reply to Alice" }));
    await user.type(screen.getByRole("textbox", { name: "Reply body" }), "Please confirm.");
    const send = screen.getByRole("button", { name: "Send" });
    await user.click(send);
    expect(await screen.findByRole("alert")).toHaveTextContent("Try again");
    expect(screen.getByRole("textbox", { name: "Reply body" })).toHaveValue("Please confirm.");
    await user.click(send);
    await waitFor(() => expect(screen.queryByRole("textbox", { name: "Reply body" })).toBeNull());
    expect(attempts).toHaveLength(2);
    for (const data of attempts) expect(data).toMatchObject({ reply_to_id: "e1", thread_id: "t1" });
  });

  it("shows inbox emails from the backend", async () => {
    render(<App />);
    expect(await screen.findByText("Welcome to the demo")).toBeInTheDocument();
  });

  it("shows the sender email address in thread view", async () => {
    window.location.hash = "#/email/t1";

    render(<App />);

    expect(await screen.findByText("Welcome to the demo")).toBeInTheDocument();
    expect(screen.getByText(/<alice@example\.com>/)).toBeInTheDocument();
  });
});
