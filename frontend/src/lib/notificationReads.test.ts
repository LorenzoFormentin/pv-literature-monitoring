import { expect, it, vi } from "vitest";
import {
  createNotificationReadQueue,
  type NotificationRead,
} from "./notificationReads";

function heldRead() {
  let release!: () => void;
  const promise = new Promise<void>((resolve) => {
    release = resolve;
  });
  return { promise, release };
}

it("keeps a link read behind a delayed read, coalesces the same ID and continues after errors", async () => {
  const held = heldRead();
  const send = vi.fn(async (action: NotificationRead) => {
    if ("id" in action && action.id === 1) await held.promise;
    if ("id" in action && action.id === 2) throw new Error("offline");
  });
  const failed = vi.fn();
  const busy = vi.fn();
  const queue = createNotificationReadQueue(send, busy, failed);
  queue.add({ id: 1 });
  queue.add({ id: 2 });
  queue.add({ id: 2 });
  queue.add({ id: 3 });
  expect(send).toHaveBeenCalledTimes(1);
  held.release();
  await vi.waitFor(() => expect(busy).toHaveBeenLastCalledWith(false));
  expect(send.mock.calls.map(([action]) => action)).toEqual([
    { id: 1 },
    { id: 2 },
    { id: 3 },
  ]);
  expect(failed).toHaveBeenCalledExactlyOnceWith(new Error("offline"));
});

it("serializes a link read behind collective marking and drops queued actions on logout", async () => {
  const held = heldRead();
  const send = vi.fn<
    (action: NotificationRead, signal: AbortSignal) => Promise<void>
  >(() => held.promise);
  const failed = vi.fn();
  const queue = createNotificationReadQueue(send, vi.fn(), failed);
  const collective = { tokens: ["signed-page"], ids: new Set([1, 2]) };
  expect(queue.add(collective)).toBe(true);
  expect(queue.add({ id: 3 })).toBe(true);
  expect(send.mock.calls[0][0]).toBe(collective);
  queue.stop();
  expect(send.mock.calls[0][1].aborted).toBe(true);
  expect(queue.add({ id: 4 })).toBe(false);
  held.release();
  await held.promise;
  expect(send).toHaveBeenCalledTimes(1);
  expect(failed).not.toHaveBeenCalled();
});

it("explicitly rejects overflow and accepts new reads after the queue drains", async () => {
  const held = heldRead();
  const send = vi.fn(async () => held.promise);
  const busy = vi.fn();
  const queue = createNotificationReadQueue(send, busy, vi.fn());
  for (let id = 0; id <= 20; id++) expect(queue.add({ id })).toBe(true);
  expect(queue.add({ id: 21 })).toBe(false);
  held.release();
  await vi.waitFor(() => expect(busy).toHaveBeenLastCalledWith(false));
  expect(queue.add({ id: 21 })).toBe(true);
  await vi.waitFor(() => expect(send).toHaveBeenCalledTimes(22));
});
