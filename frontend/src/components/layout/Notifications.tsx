import { Link } from "react-router";
import type { NotificationFilter, SessionInfo } from "../../api/client";
import { useAuth } from "../../auth/context";
import {
  notificationDisplay,
  notificationPath,
} from "../../lib/notificationDisplay";
import { isRead, visibleNotificationItems } from "../../lib/notificationFeed";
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
  const items = visibleNotificationItems(feed.pages, feed.status === "unread");
  const label = feed.count
    ? `Notifications, ${feed.count} unread`
    : "Notifications";
  return (
    <>
      <Dropdown
        label={label}
        onOpenChange={feed.setOpen}
        panelClassName={styles.panel}
        drawer
        trigger={
          <span className={styles.bell}>
            <Icon name="bell" />
            {Boolean(feed.count) && (
              <span className={styles.count}>{feed.count}</span>
            )}
          </span>
        }
      >
        <div className={styles.header}>
          <h2>Notifications</h2>
          <button
            type="button"
            className={styles.close}
            aria-label="Close notifications"
            onClick={(event) =>
              event.currentTarget.closest("details")?.removeAttribute("open")
            }
          >
            <Icon name="x" />
          </button>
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
            <button
              type="button"
              className={styles.action}
              onClick={feed.retry}
            >
              Retry
            </button>
          </p>
        )}
        {feed.olderReset && (
          <p role="status">
            The feed changed. Load older notifications again to see them.
          </p>
        )}
        {feed.pages.length > 1 && (
          <p className="caption">
            Older pages reflect their last load.{" "}
            <button
              type="button"
              className={styles.action}
              onClick={feed.reloadFromFirst}
            >
              Reload from first page
            </button>
          </p>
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
                <li
                  key={item.id}
                  className={`${styles.item} ${isRead(item) ? "" : styles.unread}`}
                >
                  <Icon name={display.icon} />
                  <div className={styles.content}>
                    {path ? (
                      <Link
                        to={path}
                        className={styles.title}
                        onClick={() => {
                          if (!isRead(item)) feed.markRead(item.id);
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
                      {isRead(item) ? "Read" : "Unread"}
                    </p>
                  </div>
                  {!isRead(item) && (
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
        {feed.atPageLimit && feed.pages.at(-1)?.next_cursor && (
          <p role="status">
            This view has reached its page limit. Refine the filter or reload
            from the first page.
          </p>
        )}
        {!feed.atPageLimit && feed.pages.at(-1)?.next_cursor && (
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
          <Link
            to="/activity-log"
            className={styles.action}
            onClick={(event) =>
              event.currentTarget.closest("details")?.removeAttribute("open")
            }
          >
            View all in activity log
          </Link>
        </footer>
      </Dropdown>
      {feed.readError && (
        <div role="alert" className={styles.readAlert}>
          Could not mark notifications as read.{" "}
          <button
            type="button"
            className={styles.action}
            onClick={feed.dismissReadError}
          >
            Dismiss
          </button>
        </div>
      )}
    </>
  );
}
