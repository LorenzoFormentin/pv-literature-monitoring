export type NotificationRead =
  { id: number } | { tokens: string[]; ids: Set<number> };

const MAX_PENDING_READS = 20;

export function createNotificationReadQueue(
  send: (action: NotificationRead, signal: AbortSignal) => Promise<void>,
  busy: (value: boolean) => void,
  failed: (error: unknown) => void,
) {
  const pending: NotificationRead[] = [];
  let running: NotificationRead | undefined;
  let controller: AbortController | undefined;
  let stopped = false;

  async function drain() {
    if (controller) return;
    const request = new AbortController();
    controller = request;
    busy(true);
    try {
      while (!request.signal.aborted && (running = pending.shift())) {
        try {
          await send(running, request.signal);
        } catch (error) {
          if (!request.signal.aborted) failed(error);
        }
      }
    } finally {
      running = undefined;
      controller = undefined;
      if (!stopped) busy(false);
    }
  }

  return {
    add(action: NotificationRead) {
      if (stopped) return false;
      if (
        "id" in action &&
        [running, ...pending].some(
          (other) => other && "id" in other && other.id === action.id,
        )
      ) {
        return true;
      }
      if (pending.length >= MAX_PENDING_READS) return false;
      pending.push(action);
      void drain();
      return true;
    },
    stop() {
      stopped = true;
      pending.length = 0;
      controller?.abort();
    },
  };
}
