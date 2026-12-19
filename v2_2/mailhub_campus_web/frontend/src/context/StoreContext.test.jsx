import { act, fireEvent, render, renderHook, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { StoreProvider, useStore } from "./StoreContext";
import App from "../App";

const fixture = vi.hoisted(() => ({ teacher: true, api: { baseUrl: "/api" } }));
vi.mock("../teacherMode", () => ({ get TEACHER_MODE() { return fixture.teacher; } }));
vi.mock("../apiClient", () => ({ api: fixture.api }));
const response = { mail: { user: {}, emails: [], drafts: [], labels: [] } };

beforeEach(() => {
  fixture.teacher = true;
  Object.assign(fixture.api, {
    getMailbox: vi.fn().mockResolvedValue(response),
    deleteDraft: vi.fn().mockResolvedValue(response),
    saveDraft: vi.fn().mockResolvedValue({ ...response, draft_id: "saved-draft" }),
    sendMail: vi.fn().mockResolvedValue(response),
    uploadFiles: vi.fn().mockResolvedValue({ files: ["uploaded"] }),
  });
});
async function store() {
  const hook = renderHook(() => useStore(), { wrapper: StoreProvider });
  await waitFor(() => expect(hook.result.current.isLoading).toBe(false));
  return hook;
}

describe("shared action contracts", () => {
  it.each([true, false])("teacher=%s keeps a rejected message editable and clears it only after a successful retry", async teacher => {
    fixture.teacher = teacher;
    const current = { ...response, user_id: "teacher", mail: {
      ...response.mail, user: { username: "Teacher", email: "teacher@example.test" },
    } };
    fixture.api.getMailbox.mockResolvedValue(current);
    const message = "Invalid To recipient address; use name@example.com or Name <name@example.com>.";
    let finishRetry;
    fixture.api.sendMail.mockRejectedValueOnce(new Error(message))
      .mockImplementationOnce(() => new Promise(resolve => { finishRetry = resolve; }));
    fixture.api.uploadFiles.mockResolvedValue({ files: [{
      id: "kept", name: "Kept.pdf", filename: "Kept.pdf", type: "application/pdf", size: "1 KB", url: "/api/files/Kept.pdf",
    }] });
    window.location.hash = "#/inbox";
    try {
      const { container } = render(<App />);
      fireEvent.click(await screen.findByRole("button", { name: "Compose" }));
      fireEvent.change(container.querySelector("#to-input"), { target: { value: "it@example.teststudent@example.test" } });
      fireEvent.change(screen.getByPlaceholderText("Subject"), { target: { value: "Keep my subject" } });
      fireEvent.change(container.querySelector("textarea"), { target: { value: "Keep my explanation" } });
      fireEvent.change(container.querySelector('input[type="file"]'), { target: { files: [new File(["x"], "Kept.pdf")] } });
      await screen.findByText("Kept.pdf");
      fireEvent.click(screen.getByRole("button", { name: "Send" }));
      expect(await screen.findByRole("alert")).toHaveTextContent(message);
      expect(screen.queryByText("Mailbox unavailable")).not.toBeInTheDocument();
      expect(screen.getByDisplayValue("Keep my subject")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Keep my explanation")).toBeInTheDocument();
      expect(screen.getByText("Kept.pdf")).toBeInTheDocument();
      expect(fixture.api.deleteDraft).not.toHaveBeenCalled();
      fireEvent.change(container.querySelector("#to-input"), { target: { value: "student@example.test" } });
      const send = screen.getByRole("button", { name: "Send" });
      fireEvent.click(send);
      fireEvent.click(send);
      await waitFor(() => expect(fixture.api.sendMail).toHaveBeenCalledTimes(2));
      expect(send).toBeDisabled();
      await act(async () => { finishRetry(current); });
      await waitFor(() => expect(screen.queryByText("New Message")).not.toBeInTheDocument());
      fireEvent.click(screen.getByRole("button", { name: "Compose" }));
      expect(container.querySelector("#to-input")).toHaveValue("");
      expect(screen.getByPlaceholderText("Subject")).toHaveValue("");
      expect(container.querySelector("textarea")).toHaveValue("");
      expect(screen.queryByText("Kept.pdf")).not.toBeInTheDocument();
    } finally {
      window.location.hash = "";
    }
  });

  it.each([true, false])("teacher=%s returns an action failure and exposes its message", async teacher => {
    fixture.teacher = teacher;
    fixture.api.deleteDraft.mockRejectedValue(new Error("Deletion failed"));
    const { result } = await store();
    let outcome;
    await act(async () => { outcome = await result.current.deleteDraft("draft"); });
    expect(outcome).toBe(null);
    expect(result.current.error).toBe("Deletion failed");
  });

  it("serializes teacher autosave before send and uses the resulting draft identity", async () => {
    let finishSave;
    fixture.api.saveDraft.mockReturnValue(new Promise(resolve => { finishSave = resolve; }));
    const { result } = await store();
    let save, send;
    act(() => {
      save = result.current.saveDraft({ subject: "Course" });
      send = result.current.sendEmail({ to: "student@example.test" });
    });
    await waitFor(() => expect(fixture.api.saveDraft).toHaveBeenCalledTimes(1));
    expect(fixture.api.sendMail).not.toHaveBeenCalled();
    await act(async () => {
      finishSave({ ...response, draft_id: "saved-draft" });
      await Promise.all([save, send]);
    });
    expect(fixture.api.sendMail).toHaveBeenCalledWith({ to: "student@example.test", draft_id: "saved-draft" });
    expect(result.current.currentDraftId).toBe(null);
  });

  it.each([true, false])("teacher=%s preserves the configured attachment admission", async teacher => {
    fixture.teacher = teacher;
    const { result } = await store();
    const files = [{ size: 50 * 1024 * 1024 + 1 }];
    if (teacher) {
      await expect(result.current.uploadAttachments(files)).rejects.toThrow("50 MiB");
      expect(fixture.api.uploadFiles).not.toHaveBeenCalled();
    } else {
      await act(async () => { expect(await result.current.uploadAttachments(files)).toEqual(["uploaded"]); });
      expect(fixture.api.uploadFiles).toHaveBeenCalledWith(files);
    }
  });

  it("keeps the teacher mailbox and open draft after an attachment upload fails", async () => {
    const draft = {
      id: "draft-before-upload", threadId: "draft-thread", folder: "drafts", read: true,
      from: { name: "Draft", email: "teacher@example.test" },
      to: [{ email: "student@example.test" }], labels: [], timestamp: "2026-01-01T09:00:00Z",
      subject: "Keep this draft", body: "This explanation is already written.", snippet: "Draft text",
      attachments: [{ id: "existing", name: "Existing.pdf", filename: "Existing.pdf", size: "1 KB", url: "/files/existing.pdf" }],
    };
    fixture.api.getMailbox.mockResolvedValue({ ...response, mail: { ...response.mail, emails: [draft], drafts: [draft] } });
    fixture.api.uploadFiles.mockRejectedValue(new TypeError("Failed to fetch"));
    const alert = vi.spyOn(window, "alert").mockImplementation(() => {});
    window.location.hash = "#/drafts";
    try {
      const { container } = render(<App />);
      fireEvent.click(await screen.findByText("Keep this draft"));
      await screen.findByDisplayValue("This explanation is already written.");
      const file = new File(["synthetic"], "New-attachment.pdf", { type: "application/pdf" });
      const picker = container.querySelector('input[type="file"]');
      fireEvent.change(picker, { target: { files: [file] } });
      await waitFor(() => expect(alert).toHaveBeenCalledWith("Failed to fetch"));
      expect(fixture.api.uploadFiles).toHaveBeenCalledWith([file]);
      expect(screen.queryByText("Mailbox unavailable")).not.toBeInTheDocument();
      expect(screen.getByPlaceholderText("Search mail")).toBeInTheDocument();
      expect(screen.getByText("New Message")).toBeInTheDocument();
      expect(screen.getByDisplayValue("student@example.test")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Keep this draft")).toBeInTheDocument();
      expect(screen.getByDisplayValue("This explanation is already written.")).toBeInTheDocument();
      expect(screen.getByText("Existing.pdf")).toBeInTheDocument();
      expect(screen.queryByText("Syncing...")).not.toBeInTheDocument();
      expect(fixture.api.deleteDraft).not.toHaveBeenCalled();
      expect(fixture.api.sendMail).not.toHaveBeenCalled();
      expect(fixture.api.getMailbox).toHaveBeenCalledTimes(1);
    } finally {
      alert.mockRestore();
      window.location.hash = "";
    }
  });

  it("preserves the default mode upload error and resets syncing", async () => {
    fixture.teacher = false;
    const failure = new TypeError("Failed to fetch");
    fixture.api.uploadFiles.mockRejectedValue(failure);
    const { result } = await store();
    await act(async () => {
      await expect(result.current.uploadAttachments([new File(["x"], "attachment.txt")])).rejects.toBe(failure);
    });
    expect(result.current.error).toBe("Failed to fetch");
    expect(result.current.isSyncing).toBe(false);
  });
});


describe("mail delivery refresh is independent of notification toasts", () => {
  it.each([true, false].flatMap(teacher => ["disabled", "enabled", "mutation-disabled", "poll-error"].map(mode => [teacher, mode])))(
    "teacher=%s refreshes mailbox with mode=%s and preserves the actual notification flag",
    async (teacher, mode) => {
      fixture.teacher = teacher;
      const initiallyEnabled = mode === "enabled" || mode === "mutation-disabled";
      const current = { ...response, enable_notifications: initiallyEnabled };
      fixture.api.getMailbox.mockResolvedValue(current);
      vi.useFakeTimers();
      const hook = renderHook(() => useStore(), { wrapper: StoreProvider });
      try {
        await act(async () => { await Promise.resolve(); });
        expect(hook.result.current.isLoading).toBe(false);
        expect(fixture.api.getMailbox).toHaveBeenCalledTimes(1);
        if (mode === "mutation-disabled") {
          fixture.api.sendMail.mockResolvedValue({ ...current, enable_notifications: false });
          await act(async () => { await hook.result.current.sendEmail({ to: "student@example.test", body: "Synthetic reply" }); });
          expect(fixture.api.sendMail).toHaveBeenCalledTimes(1);
        }
        const incoming = { id: "new-from-native-delivery", folder: "inbox", read: false,
          from: { name: "Student", email: "student@example.test" }, subject: "A new question" };
        const next = { ...current, enable_notifications: mode === "enabled",
          mail: { ...current.mail, emails: [incoming] } };
        fixture.api.getMailbox.mockResolvedValue(next);
        if (mode === "poll-error") {
          fixture.api.getMailbox.mockRejectedValueOnce(new TypeError("Temporary connection failure"));
          await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
          expect(fixture.api.getMailbox).toHaveBeenCalledTimes(2);
          expect(hook.result.current.state.emails).toEqual([]);
        }
        await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
        expect(fixture.api.getMailbox).toHaveBeenCalledTimes(mode === "poll-error" ? 3 : 2);
        expect(hook.result.current.state.emails).toEqual([incoming]);
        expect(hook.result.current.notifications).toHaveLength(mode === "enabled" ? 1 : 0);
        await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
        expect(hook.result.current.state.emails).toEqual([incoming]);
        expect(hook.result.current.notifications).toHaveLength(mode === "enabled" ? 1 : 0);
        expect(hook.result.current.error).toBe(null);
      } finally {
        hook.unmount();
        vi.useRealTimers();
      }
    },
  );
});

it("keeps an edited open draft while mailbox polls return fresh copies of older draft text", async () => {
  const draft = {
    id: "draft-edited-during-poll", threadId: "draft-poll-thread", folder: "drafts", read: true,
    from: { name: "Teacher", email: "teacher@example.test" },
    to: [{ email: "student@example.test" }], labels: [], timestamp: "2026-01-01T09:00:00Z",
    subject: "Work in progress", body: "Original saved text", snippet: "Original saved text",
    attachments: [{ id: "kept-file", name: "Kept.pdf", filename: "Kept.pdf", size: "1 KB", url: "/files/Kept.pdf" }],
  };
  const mailbox = { ...response, enable_notifications: false,
    mail: { ...response.mail, emails: [draft], drafts: [draft] } };
  // Each real GET may return new object identities and a server snapshot older
  // than local edits; the opened compose form must retain its local values.
  fixture.api.getMailbox.mockImplementation(async () => structuredClone(mailbox));
  fixture.api.saveDraft.mockImplementation(async payload => ({
    ...structuredClone(mailbox), draft_id: draft.id,
    mail: { ...mailbox.mail, emails: [{ ...draft, ...payload }], drafts: [{ ...draft, ...payload }] },
  }));
  const previousHash = window.location.hash;
  window.location.hash = "#/drafts";
  vi.useFakeTimers();
  const view = render(<App />);
  try {
    await act(async () => { await Promise.resolve(); });
    fireEvent.click(screen.getByText("Work in progress"));
    const body = screen.getByDisplayValue("Original saved text");
    fireEvent.change(body, { target: { value: "My unsent explanation must remain" } });
    for (let poll = 1; poll <= 2; poll += 1) {
      await act(async () => { await vi.advanceTimersByTimeAsync(5000); });
      expect(fixture.api.getMailbox).toHaveBeenCalledTimes(poll + 1);
      expect(screen.getByDisplayValue("My unsent explanation must remain")).toBeInTheDocument();
      expect(screen.getByDisplayValue("student@example.test")).toBeInTheDocument();
      expect(screen.getByDisplayValue("Work in progress")).toBeInTheDocument();
      expect(screen.getByText("Kept.pdf")).toBeInTheDocument();
      expect(screen.getByText("New Message")).toBeInTheDocument();
    }
    expect(fixture.api.saveDraft).toHaveBeenCalledWith(expect.objectContaining({
      draft_id: draft.id, body: "My unsent explanation must remain",
    }));
    expect(fixture.api.sendMail).not.toHaveBeenCalled();
    expect(fixture.api.deleteDraft).not.toHaveBeenCalled();
  } finally {
    view.unmount();
    vi.useRealTimers();
    window.location.hash = previousHash;
  }
});


describe.each([false, true])("poll lifecycle with teacher=%s", teacher => {
  it("cleans up the poll interval when the provider unmounts", async () => {
    fixture.teacher = teacher;
    fixture.api.getMailbox.mockResolvedValue({ ...response, enable_notifications: false });
    vi.useFakeTimers();
    let hook;
    try {
      await act(async () => { hook = renderHook(() => useStore(), { wrapper: StoreProvider }); });
      hook.unmount();
      const calls = fixture.api.getMailbox.mock.calls.length;
      await act(async () => { await vi.advanceTimersByTimeAsync(15000); });
      expect(fixture.api.getMailbox).toHaveBeenCalledTimes(calls);
    } finally {
      hook?.unmount();
      vi.useRealTimers();
    }
  });
});
