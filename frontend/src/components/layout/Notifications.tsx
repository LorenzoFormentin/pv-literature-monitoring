import { useState } from "react";
import { Link } from "react-router";
import { NOTIFICATIONS } from "../../mocks/notifications";
import { Icon } from "../ui/Icon";
import { Tabs } from "../ui/Tabs";
import { Dropdown } from "./Dropdown";
import styles from "./Notifications.module.css";

const TABS = [
  { value: "all", label: "All" },
  { value: "unread", label: "Unread" },
];

export function Notifications() {
  const [tab, setTab] = useState("all");
  const shown = NOTIFICATIONS.filter((item) => tab === "all" || item.unread);
  const bell = (
    <span className={styles.bell}>
      <Icon name="bell" />
      {NOTIFICATIONS.some((item) => item.unread) && (
        <span className={styles.dot} />
      )}
    </span>
  );
  return (
    <Dropdown label="Notifications" trigger={bell}>
      <h2>Notifications</h2>
      <Tabs options={TABS} value={tab} onChange={setTab} />
      <ul className={styles.list}>
        {shown.map((item) => (
          <li key={item.title} className={styles.item}>
            <Icon name={item.icon} />
            <div>
              <p className={styles.title}>{item.title}</p>
              <p className="caption">{item.detail}</p>
            </div>
            {item.unread && (
              <span className={styles.unread} role="img" aria-label="Unread" />
            )}
          </li>
        ))}
      </ul>
      <Link to="/activity-log">View all in activity log</Link>
    </Dropdown>
  );
}
