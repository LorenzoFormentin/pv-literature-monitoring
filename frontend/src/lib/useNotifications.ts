import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  type NotificationFilter,
  type NotificationPage,
  type SessionInfo,
} from "../api/client";
import { useAuth } from "../auth/context";

const configuredPoll = Number(import.meta.env.VITE_NOTIFICATIONS_POLL_MS);
const pollMs =
  Number.isFinite(configuredPoll) && configuredPoll > 0
    ? configuredPoll
    : 30_000;
const maxObservedPages = 100;

export function useNotifications(role: SessionInfo["role"]) {
  const { refreshSession } = useAuth();
  const [open, setOpen] = useState(false);
  const [status, setStatus] = useState<NotificationFilter>("all");
  const currentFilter = useRef<NotificationFilter>("all");
  const [pages, setPages] = useState<NotificationPage[]>([]);
  const [count, setCount] = useState<number>();
  const [listError, setListError] = useState(false);
  const [readError, setReadError] = useState(false);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [observedCount, setObservedCount] = useState(0);
  const pagesRef = useRef<NotificationPage[]>([]);
  const observed = useRef(new Set<string>());
  const observationLimit = useRef(false);
  const requests = useRef({
    count: null as AbortController | null,
    list: null as AbortController | null,
    read: null as AbortController | null,
    countFailures: 0,
    listFailures: 0,
  });

  const checkSession = useCallback(
    (error: unknown) => {
      if (
        error instanceof ApiError &&
        (error.status === 401 || error.status === 409)
      ) {
        for (const controller of [
          requests.current.count,
          requests.current.list,
          requests.current.read,
        ]) {
          controller?.abort();
        }
        observed.current.clear();
        observationLimit.current = false;
        pagesRef.current = [];
        setObservedCount(0);
        setPages([]);
        setCount(undefined);
        void refreshSession();
      }
    },
    [refreshSession],
  );

  const refreshCount = useCallback(async () => {
    const state = requests.current;
    if (state.count) return;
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

  const fetchPages = useCallback(
    async (more: boolean) => {
      const state = requests.current;
      if (state.list) return;
      const start = pagesRef.current;
      let cursor = more ? start.at(-1)?.next_cursor : null;
      if (more && !cursor) return;
      const request = new AbortController();
      state.list = request;
      const filter = currentFilter.current;
      setLoading(true);
      try {
        const next = more ? [...start] : [];
        const pageCount = more ? 1 : Math.max(1, start.length);
        for (let index = 0; index < pageCount; index++) {
          const page = await api.notifications(
            role,
            filter,
            cursor ?? null,
            request.signal,
          );
          next.push(page);
          cursor = page.next_cursor;
          if (!cursor) break;
        }
        if (request.signal.aborted) return;
        state.listFailures = 0;
        for (const page of next) {
          const token = page.observation_token;
          if (!token || observed.current.has(token)) continue;
          if (observed.current.size < maxObservedPages)
            observed.current.add(token);
          else observationLimit.current = true;
        }
        setObservedCount(
          observationLimit.current
            ? maxObservedPages + 1
            : observed.current.size,
        );
        pagesRef.current = next;
        setPages(next);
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
    [checkSession, role],
  );

  useEffect(() => {
    const state = requests.current;
    return () => {
      state.count?.abort();
      state.list?.abort();
      state.read?.abort();
      state.count = state.list = state.read = null;
    };
  }, []);

  useEffect(() => {
    let active = true;
    let timeout: ReturnType<typeof setTimeout>;
    const refresh = async () => {
      if (document.visibilityState === "visible") {
        await Promise.all([refreshCount(), open && fetchPages(false)]);
      }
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
  }, [open, status, refreshCount, fetchPages]);

  function changeStatus(value: NotificationFilter) {
    if (value === status) return;
    const state = requests.current;
    state.list?.abort();
    state.list = null;
    currentFilter.current = value;
    pagesRef.current = [];
    setPages([]);
    setListError(false);
    setStatus(value);
  }

  async function markRead(id?: number) {
    const state = requests.current;
    if (state.read) return;
    const tokens = id === undefined ? [...observed.current] : [];
    if (id === undefined && (tokens.length === 0 || observationLimit.current))
      return;
    const request = new AbortController();
    state.read = request;
    setSaving(true);
    setReadError(false);
    try {
      if (id === undefined) {
        await api.readObservedNotifications(role, tokens, request.signal);
        for (const token of tokens) observed.current.delete(token);
        setObservedCount(
          observationLimit.current
            ? maxObservedPages + 1
            : observed.current.size,
        );
      } else {
        await api.readNotification(role, id, request.signal);
      }
      if (request.signal.aborted) return;
      state.count?.abort();
      state.count = null;
      state.list?.abort();
      state.list = null;
      await Promise.all([refreshCount(), fetchPages(false)]);
    } catch (error) {
      if (!request.signal.aborted) {
        setReadError(true);
        checkSession(error);
      }
    } finally {
      if (state.read === request) {
        state.read = null;
        setSaving(false);
      }
    }
  }

  return {
    count,
    pages,
    status,
    changeStatus,
    setOpen,
    loading,
    saving,
    listError,
    readError,
    markRead,
    canMarkAll: observedCount > 0 && observedCount <= maxObservedPages,
    observationLimitReached: observedCount > maxObservedPages,
    loadMore: () => void fetchPages(true),
    retry: () => void fetchPages(false),
  };
}
