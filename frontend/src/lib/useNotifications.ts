import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  type NotificationFilter,
  type SessionInfo,
} from "../api/client";
import { useAuth } from "../auth/context";
import {
  confirmNotificationReads,
  MAX_LOADED_NOTIFICATION_PAGES,
  observedUnread,
  refreshNotificationHead,
  type FeedPage,
} from "./notificationFeed";
import {
  createNotificationReadQueue,
  type NotificationRead,
} from "./notificationReads";

const configuredPoll = Number(import.meta.env.VITE_NOTIFICATIONS_POLL_MS);
const pollMs =
  Number.isFinite(configuredPoll) && configuredPoll > 0
    ? configuredPoll
    : 30_000;

export function useNotifications(role: SessionInfo["role"]) {
  const { refreshSession } = useAuth();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<NotificationFilter>("all");
  const [pages, setPages] = useState<FeedPage[]>([]);
  const [count, setCount] = useState<number>();
  const [listError, setListError] = useState(false);
  const [readError, setReadError] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [olderReset, setOlderReset] = useState(false);
  const view = useRef({
    open: false,
    status: "all" as NotificationFilter,
    pages: [] as FeedPage[],
  });
  const reads = useRef<ReturnType<typeof createNotificationReadQueue> | null>(
    null,
  );
  const requests = useRef({
    count: null as AbortController | null,
    list: null as AbortController | null,
    invalid: false,
    countFailures: 0,
    listFailures: 0,
  });

  const savePages = useCallback((next: FeedPage[]) => {
    view.current.pages = next;
    setPages(next);
  }, []);

  const cancelList = useCallback(() => {
    const state = requests.current;
    state.list?.abort();
    state.list = null;
    setLoading(false);
  }, []);

  const checkSession = useCallback(
    (error: unknown) => {
      if (!(error instanceof ApiError) || ![401, 409].includes(error.status))
        return;
      requests.current.invalid = true;
      requests.current.count?.abort();
      cancelList();
      reads.current?.stop();
      setSaving(false);
      savePages([]);
      setCount(undefined);
      void refreshSession();
    },
    [cancelList, refreshSession, savePages],
  );

  const refreshCount = useCallback(async () => {
    const state = requests.current;
    if (state.invalid || state.count) return;
    const request = new AbortController();
    state.count = request;
    try {
      const result = await api.unreadNotifications(role, request.signal);
      if (!request.signal.aborted) {
        state.countFailures = 0;
        setCount(result.count);
      }
    } catch (error) {
      if (!request.signal.aborted) {
        state.countFailures++;
        checkSession(error);
      }
    } finally {
      if (state.count === request) state.count = null;
    }
  }, [checkSession, role]);

  const fetchPage = useCallback(
    async (more = false) => {
      const state = requests.current;
      const current = view.current;
      if (state.invalid || state.list || !current.open) return;
      const cursor = more ? current.pages.at(-1)?.next_cursor : null;
      if (
        more &&
        (!cursor || current.pages.length >= MAX_LOADED_NOTIFICATION_PAGES)
      )
        return;
      const request = new AbortController();
      state.list = request;
      setLoading(true);
      try {
        const page = await api.notifications(
          role,
          current.status,
          cursor ?? null,
          request.signal,
        );
        if (request.signal.aborted) return;
        state.listFailures = 0;
        if (more) {
          savePages([...current.pages, page]);
          setOlderReset(false);
        } else {
          const next = refreshNotificationHead(current.pages, page);
          savePages(next.pages);
          if (next.resetOlder) setOlderReset(true);
        }
        setListError(false);
      } catch (error) {
        if (!request.signal.aborted) {
          state.listFailures++;
          setListError(true);
          checkSession(error);
        }
      } finally {
        if (state.list === request) {
          state.list = null;
          setLoading(false);
        }
      }
    },
    [checkSession, role, savePages],
  );

  useEffect(() => {
    const state = requests.current;
    const queue = createNotificationReadQueue(
      async (action, signal) => {
        const ids = "id" in action ? new Set([action.id]) : action.ids;
        if ("id" in action) {
          await api.readNotification(role, action.id, signal);
        } else {
          await api.readObservedNotifications(role, action.tokens, signal);
        }
        if (signal.aborted) return;
        cancelList();
        savePages(confirmNotificationReads(view.current.pages, ids));
        state.count?.abort();
        state.count = null;
        void refreshCount();
        void fetchPage();
      },
      setSaving,
      (error) => {
        setReadError(true);
        checkSession(error);
      },
    );
    reads.current = queue;
    return () => {
      queue.stop();
      reads.current = null;
      state.count?.abort();
      state.list?.abort();
      state.count = state.list = null;
    };
  }, [cancelList, checkSession, fetchPage, refreshCount, role, savePages]);

  useEffect(() => {
    let active = true;
    let timeout: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      if (document.visibilityState === "visible")
        await Promise.all([refreshCount(), fetchPage()]);
    };
    const poll = async () => {
      await refresh();
      if (!active) return;
      const failures = Math.max(
        requests.current.countFailures,
        open ? requests.current.listFailures : 0,
      );
      timeout = setTimeout(
        () => void poll(),
        pollMs * 2 ** Math.min(failures, 4),
      );
    };
    const onFocus = () => void refresh();
    void poll();
    window.addEventListener("focus", onFocus);
    document.addEventListener("visibilitychange", onFocus);
    return () => {
      active = false;
      clearTimeout(timeout);
      window.removeEventListener("focus", onFocus);
      document.removeEventListener("visibilitychange", onFocus);
    };
  }, [open, status, refreshCount, fetchPage]);

  function resetView() {
    cancelList();
    savePages([]);
    setOlderReset(false);
    setListError(false);
  }

  function changeStatus(value: NotificationFilter) {
    if (value === view.current.status) return;
    view.current.status = value;
    resetView();
    setStatus(value);
  }

  function changeOpen(value: boolean) {
    if (value === view.current.open) return;
    view.current.open = value;
    if (!value) resetView();
    setOpen(value);
  }

  function markRead(id?: number) {
    let action: NotificationRead;
    if (id === undefined) {
      const observed = observedUnread(view.current.pages);
      if (!observed.tokens.length) return;
      action = observed;
    } else {
      action = { id };
    }
    if (!saving) setReadError(false);
    if (!reads.current?.add(action)) setReadError(true);
  }

  return {
    count,
    pages,
    status,
    changeStatus,
    setOpen: changeOpen,
    loading,
    saving,
    listError,
    readError,
    markRead,
    olderReset,
    dismissReadError: () => setReadError(false),
    canMarkAll: observedUnread(pages).tokens.length > 0,
    atPageLimit: pages.length >= MAX_LOADED_NOTIFICATION_PAGES,
    loadMore: () => void fetchPage(true),
    retry: () => void fetchPage(),
    reloadFromFirst: () => {
      resetView();
      void fetchPage();
    },
  };
}
