import { TEACHER_MODE } from "../teacherMode";
import React, { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from "react";
import { api } from "../apiClient";

const StoreContext = createContext();

const EMPTY_STATE = {
  user: { username: "Loading...", email: "", avatar: "" },
  emails: [],
  labels: [],
  drafts: [],
};

export const useStore = () => {
  const context = useContext(StoreContext);
  if (!context) {
    throw new Error("useStore must be used within a StoreProvider");
  }
  return context;
};

export const StoreProvider = ({ children }) => {
  const [state, setState] = useState(EMPTY_STATE);
  const [userId, setUserId] = useState(null);
  const [isLoading, setIsLoading] = useState(true);
  const [isSyncing, setIsSyncing] = useState(false);
  const [error, setError] = useState(null);

  const [searchQuery, setSearchQuery] = useState("");
  const [selectedEmails, setSelectedEmails] = useState([]);
  const [isComposeOpen, setIsComposeOpen] = useState(false);
  const [activeCategory, setActiveCategory] = useState("primary");
  const [isSearchModalOpen, setIsSearchModalOpen] = useState(false);
  const [currentDraftId, setCurrentDraftIdState] = useState(null);
  const currentDraftRef = useRef(null);
  const draftSaveQueue = useRef(Promise.resolve());
  const [draftToEdit, setDraftToEdit] = useState(null);
  const setCurrentDraftId = useCallback((id) => {
    currentDraftRef.current = id;
    setCurrentDraftIdState(id);
  }, []);
  const openDraft = useCallback((draft) => {
    setCurrentDraftId(draft.id);
    setDraftToEdit(draft);
    setIsComposeOpen(true);
  }, [setCurrentDraftId]);
  const [notifications, setNotifications] = useState([]);
  const knownEmailIds = useRef(new Set());
  const notificationsEnabled = useRef(false);

  const applyMailResponse = useCallback((response) => {
    if (!response || !response.mail) return;
    setState(response.mail);
    setUserId(response.user_id || null);
    if (response.enable_notifications !== undefined) {
      notificationsEnabled.current = !!response.enable_notifications;
    }
  }, []);

  const runAction = useCallback(async (action, after) => {
    setError(null);
    setIsSyncing(true);
    try {
      const response = await action();
      applyMailResponse(response);
      if (after) after(response);
      return response;
    } catch (err) {
      setError(err.message || "Request failed");
      return null;
    } finally {
      setIsSyncing(false);
    }
  }, [applyMailResponse]);

  const refreshState = useCallback(async () => {
    setError(null);
    setIsLoading(true);
    try {
      const response = await api.getMailbox();
      applyMailResponse(response);
    } catch (err) {
      setError(err.message || "Failed to load mail state");
    } finally {
      setIsLoading(false);
    }
  }, [applyMailResponse]);

  useEffect(() => {
    refreshState();
  }, [refreshState]);

  // Keep mail current; the notification preference controls only toast alerts.
  useEffect(() => {
    const interval = setInterval(async () => {
      try {
        const response = await api.getMailbox();
        if (!response || !response.mail) return;
        applyMailResponse(response);
        const emails = response.mail.emails || [];
        const inboxEmails = emails.filter((e) => e.folder === "inbox");
        const newEmails = [];
        inboxEmails.forEach((e) => {
          if (!knownEmailIds.current.has(e.id)) {
            knownEmailIds.current.add(e.id);
            newEmails.push(e);
          }
        });
        if (notificationsEnabled.current && newEmails.length > 0) {
          setNotifications((prev) => [
            ...prev,
            ...newEmails.map((e) => ({
              id: e.id,
              from: e.from?.name || e.from?.email || "Unknown",
              subject: e.subject || "(no subject)",
              snippet: e.snippet || "",
              timestamp: Date.now(),
            })),
          ]);
        }
      } catch (_) {
        // Silently ignore poll errors
      }
    }, 5000);
    return () => clearInterval(interval);
  }, [applyMailResponse]);

  // Seed known IDs from initial load
  useEffect(() => {
    if (state.emails && state.emails.length > 0 && knownEmailIds.current.size === 0) {
      state.emails.forEach((e) => knownEmailIds.current.add(e.id));
    }
  }, [state.emails]);

  const dismissNotification = useCallback((notifId) => {
    setNotifications((prev) => prev.filter((n) => n.id !== notifId));
  }, []);

  const updateEmail = useCallback(
    (emailId, updates) =>
      runAction(() => api.updateEmail(emailId, updates)),
    [runAction]
  );

  const bulkUpdateEmails = useCallback(
    (emailIds, updates) =>
      runAction(() => api.bulkUpdate(emailIds, updates), () => setSelectedEmails([])),
    [runAction]
  );

  const deleteEmails = useCallback(
    (emailIds) =>
      runAction(() => api.deleteEmails(emailIds), () => setSelectedEmails([])),
    [runAction]
  );

  const archiveEmails = useCallback(
    (emailIds) =>
      runAction(() => api.archiveEmails(emailIds), () => setSelectedEmails([])),
    [runAction]
  );

  const sendEmail = useCallback(
    (emailData) => {
      const submit = () => runAction(
        () => api.sendMail({ ...emailData, draft_id: TEACHER_MODE ? currentDraftRef.current : currentDraftId }),
        () => setCurrentDraftId(null)
      );
      return TEACHER_MODE ? draftSaveQueue.current.then(submit) : submit();
    },
    [currentDraftId, runAction, setCurrentDraftId]
  );

  const saveDraft = useCallback(
    (draftData) => {
      const hasContent = Boolean(draftData?.to || draftData?.cc || draftData?.bcc ||
        draftData?.subject || draftData?.body || (draftData?.attachments || []).length);
      if (!TEACHER_MODE) {
        if (!hasContent && !currentDraftId) return;
        runAction(
          () => api.saveDraft({ ...draftData, draft_id: currentDraftId }),
          (response) => setCurrentDraftId(response?.draft_id || currentDraftId)
        );
        return;
      }
      if (!hasContent && !currentDraftRef.current) return Promise.resolve(null);
      const queued = draftSaveQueue.current.then(() => runAction(
        () => api.saveDraft({ ...draftData, draft_id: currentDraftRef.current }),
        (response) => setCurrentDraftId(response.draft_id || currentDraftRef.current)
      ));
      draftSaveQueue.current = queued.catch(() => null);
      return queued;
    },
    [currentDraftId, runAction, setCurrentDraftId]
  );

  const uploadAttachments = useCallback(async (files) => {
    if (!files || files.length === 0) return [];
    if (TEACHER_MODE && Array.from(files).some((file) => file.size > 50 * 1024 * 1024)) {
      throw new Error("Each attachment must be 50 MiB or smaller.");
    }
    setError(null);
    setIsSyncing(true);
    try {
      const response = await api.uploadFiles(files);
      return response?.files || [];
    } catch (err) {
      if (!TEACHER_MODE) setError(err.message || "Upload failed");
      throw err;
    } finally {
      setIsSyncing(false);
    }
  }, []);

  const deleteDraft = useCallback(
    (draftId) =>
      runAction(() => api.deleteDraft(draftId), () => setCurrentDraftId(null)),
    [runAction]
  );

  const replyToEmail = useCallback(
    (threadId, body, replyAll = false, attachments = []) =>
      runAction(() =>
        api.replyMail({ thread_id: threadId, body, reply_all: replyAll, attachments })
      ),
    [runAction]
  );

  const toggleStar = useCallback(
    (emailId) => {
      const email = state.emails.find((item) => item.id === emailId);
      if (!email) return;
      updateEmail(emailId, { starred: !email.starred });
    },
    [state.emails, updateEmail]
  );

  const toggleImportant = useCallback(
    (emailId) => {
      const email = state.emails.find((item) => item.id === emailId);
      if (!email) return;
      updateEmail(emailId, { important: !email.important });
    },
    [state.emails, updateEmail]
  );

  const toggleRead = useCallback(
    (emailId, status) => updateEmail(emailId, { read: status }),
    [updateEmail]
  );

  const addLabel = useCallback(
    (emailId, labelId) =>
      runAction(() => api.toggleLabel(emailId, { label_id: labelId, action: "add" })),
    [runAction]
  );

  const removeLabel = useCallback(
    (emailId, labelId) =>
      runAction(() => api.toggleLabel(emailId, { label_id: labelId, action: "remove" })),
    [runAction]
  );

  const toggleLabel = useCallback(
    (emailId, labelId) =>
      runAction(() => api.toggleLabel(emailId, { label_id: labelId, action: "toggle" })),
    [runAction]
  );

  const createLabel = useCallback(
    (name, color) => runAction(() => api.createLabel({ name, color })),
    [runAction]
  );

  const emptyTrash = useCallback(
    () => runAction(() => api.emptyTrash()),
    [runAction]
  );

  const value = useMemo(
    () => ({
      state,
      userId,
      isLoading,
      isSyncing,
      error,
      refreshState,
      searchQuery,
      setSearchQuery,
      selectedEmails,
      setSelectedEmails,
      isComposeOpen,
      setIsComposeOpen,
      activeCategory,
      setActiveCategory,
      isSearchModalOpen,
      setIsSearchModalOpen,
      currentDraftId,
      setCurrentDraftId,
      draftToEdit,
      setDraftToEdit,
      openDraft,
      updateEmail,
      bulkUpdateEmails,
      deleteEmails,
      archiveEmails,
      sendEmail,
      saveDraft,
      uploadAttachments,
      deleteDraft,
      replyToEmail,
      toggleStar,
      toggleImportant,
      toggleRead,
      addLabel,
      removeLabel,
      toggleLabel,
      createLabel,
      emptyTrash,
      notifications,
      dismissNotification,
    }),
    [
      state,
      userId,
      isLoading,
      isSyncing,
      error,
      refreshState,
      searchQuery,
      selectedEmails,
      isComposeOpen,
      activeCategory,
      isSearchModalOpen,
      currentDraftId,
      draftToEdit,
      openDraft,
      setCurrentDraftId,
      updateEmail,
      bulkUpdateEmails,
      deleteEmails,
      archiveEmails,
      sendEmail,
      saveDraft,
      uploadAttachments,
      deleteDraft,
      replyToEmail,
      toggleStar,
      toggleImportant,
      toggleRead,
      addLabel,
      removeLabel,
      toggleLabel,
      createLabel,
      emptyTrash,
      notifications,
      dismissNotification,
    ]
  );

  return <StoreContext.Provider value={value}>{children}</StoreContext.Provider>;
};
