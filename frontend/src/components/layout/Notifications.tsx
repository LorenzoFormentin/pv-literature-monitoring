import { Link } from "react-router";
import type { NotificationFilter, SessionInfo } from "../../api/client";
import { useAuth } from "../../auth/context";
import {
  notificationDisplay,
  notificationPath,
} from "../../lib/notificationDisplay";
import { useNotifications } from "../../lib/useNotifications";
import { Icon } from "../ui/Icon";
import { Tabs } from "../ui/Tabs";
import { Dropdown } from "./Dropdown";
import styles from "./Notifications.module.css";

const TABS = [
  { value: "all", label: "All" },
  { value: "unread", label: "Unread" },
];

export function Notifications() {
  const { session } = useAuth();
  return (
    session && <NotificationPanel key={session.role} role={session.role} />
  );
}

function NotificationPanel({ role }: { role: SessionInfo["role"] }) {
  const feed = useNotifications(role);
  const items = [
    ...new Map(
      feed.pages.flatMap((page) => page.items).map((item) => [item.id, item]),
    ).values(),
  ];
  const label = feed.count
    ? `Notifications, ${feed.count} unread`
    : "Notifications";
  return (
    <Dropdown
      label={label}
      onOpenChange={feed.setOpen}
      panelClassName={styles.panel}
      trigger={
        <span className={styles.bell}>
          <Icon name="bell" />
          {Boolean(feed.count) && <span className={styles.dot} />}
        </span>
      }
    >
      <div className={styles.header}>
        <h2>Notifications</h2>
        <button
          type="button"
          className={styles.action}
          disabled={!feed.canMarkAll || feed.saving}
          onClick={() => void feed.markRead()}
        >
          Mark loaded as read
        </button>
      </div>
      <Tabs
        options={TABS}
        value={feed.status}
        onChange={(value) => feed.changeStatus(value as NotificationFilter)}
      />
      {feed.listError && (
        <p role="status">
          Notifications could not be refreshed.{" "}
          <button type="button" className={styles.action} onClick={feed.retry}>
            Retry
          </button>
        </p>
      )}
      {feed.readError && (
        <p role="alert">Could not mark notifications as read.</p>
      )}
      {feed.observationLimitReached && (
        <p role="status">Use the individual read buttons for this list.</p>
      )}
      {feed.loading && !items.length && (
        <p role="status">Loading notifications…</p>
      )}
      {!items.length && !feed.loading && !feed.listError && (
        <p>
          {feed.status === "unread"
            ? "No unread notifications."
            : "No notifications."}
        </p>
      )}
      {items.length > 0 && (
        <ul className={styles.list} aria-busy={feed.loading}>
          {items.map((item) => {
            const display = notificationDisplay(item);
            const path = notificationPath(item.destination);
            return (
              <li key={item.id} className={styles.item}>
                <Icon name={display.icon} />
                <div className={styles.content}>
                  {path ? (
                    <Link
                      to={path}
                      className={styles.title}
                      onClick={() => {
                        if (!item.read_at) void feed.markRead(item.id);
                      }}
                    >
                      {display.title}
                    </Link>
                  ) : (
                    <p className={styles.title}>{display.title}</p>
                  )}
                  <p className="caption">
                    {display.detail && <>{display.detail} · </>}
                    <time dateTime={item.occurred_at}>{display.time}</time>
                    {" · "}
                    {item.read_at ? "Read" : "Unread"}
                  </p>
                </div>
                {!item.read_at && (
                  <button
                    type="button"
                    className={styles.action}
                    disabled={feed.saving}
                    aria-label={`Mark ${display.title} as read`}
                    onClick={() => void feed.markRead(item.id)}
                  >
                    <Icon name="check" />
                  </button>
                )}
              </li>
            );
          })}
        </ul>
      )}
      {feed.pages.at(-1)?.next_cursor && (
        <button
          type="button"
          className={styles.action}
          disabled={feed.loading}
          onClick={feed.loadMore}
        >
          Load more
        </button>
      )}
      <footer className={styles.footer}>
        <button type="button" className={styles.action} disabled>
          View all in activity log
        </button>
      </footer>
    </Dropdown>
  );
}
