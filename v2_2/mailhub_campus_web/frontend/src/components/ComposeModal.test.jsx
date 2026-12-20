import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import ComposeModal from "./ComposeModal";

const fixture = vi.hoisted(() => ({ teacher: true, store: null }));
vi.mock("../teacherMode", () => ({ get TEACHER_MODE() { return fixture.teacher; } }));
vi.mock("../context/StoreContext", () => ({ useStore: () => fixture.store }));

beforeEach(() => {
  fixture.teacher = true;
  fixture.store = {
    isComposeOpen: true,
    setIsComposeOpen: vi.fn(),
    currentDraftId: "draft-1",
    setCurrentDraftId: vi.fn(),
    draftToEdit: null,
    setDraftToEdit: vi.fn(),
    saveDraft: vi.fn().mockResolvedValue({ draft_id: "draft-1" }),
    sendEmail: vi.fn().mockResolvedValue({ ok: true }),
    deleteDraft: vi.fn().mockResolvedValue({ ok: true }),
    uploadAttachments: vi.fn().mockResolvedValue([]),
  };
});

describe("draft discard", () => {
  it("closes and clears a teacher draft only after successful deletion", async () => {
    let finishDelete;
    fixture.store.deleteDraft.mockReturnValue(new Promise(resolve => { finishDelete = resolve; }));
    render(<ComposeModal />);
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    expect(fixture.store.deleteDraft).toHaveBeenCalledWith("draft-1");
    expect(fixture.store.setIsComposeOpen).not.toHaveBeenCalled();
    expect(screen.getByRole("button", { name: "Discard draft" })).toBeDisabled();
    finishDelete({ ok: true });
    await waitFor(() => expect(fixture.store.setIsComposeOpen).toHaveBeenCalledWith(false));
    expect(fixture.store.setCurrentDraftId).toHaveBeenCalledWith(null);
    expect(fixture.store.setDraftToEdit).toHaveBeenCalledWith(null);
  });

  it("keeps the teacher draft and permits retry when the store reports failure", async () => {
    fixture.store.deleteDraft.mockResolvedValue(null);
    render(<ComposeModal />);
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    await waitFor(() => expect(screen.getByRole("button", { name: "Discard draft" })).toBeEnabled());
    expect(fixture.store.setIsComposeOpen).not.toHaveBeenCalled();
    expect(fixture.store.setCurrentDraftId).not.toHaveBeenCalled();
    fixture.store.deleteDraft.mockResolvedValue({ ok: true });
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    await waitFor(() => expect(fixture.store.setIsComposeOpen).toHaveBeenCalledWith(false));
    expect(fixture.store.deleteDraft).toHaveBeenCalledTimes(2);
  });

  it("retains the default immediate-close behavior without waiting for deletion", () => {
    fixture.teacher = false;
    fixture.store.deleteDraft.mockReturnValue(new Promise(() => {}));
    render(<ComposeModal />);
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    expect(fixture.store.deleteDraft).toHaveBeenCalledWith("draft-1");
    expect(fixture.store.setIsComposeOpen).toHaveBeenCalledWith(false);
  });

  it("closes a new teacher message without invoking draft deletion", async () => {
    fixture.store.currentDraftId = null;
    render(<ComposeModal />);
    fireEvent.click(screen.getByRole("button", { name: "Discard draft" }));
    await waitFor(() => expect(fixture.store.setIsComposeOpen).toHaveBeenCalledWith(false));
    expect(fixture.store.deleteDraft).not.toHaveBeenCalled();
  });
});
