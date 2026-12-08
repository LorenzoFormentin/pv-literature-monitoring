import { useAuth } from "../../auth/context";
import { Card } from "../../components/ui/Card";
import layout from "../../components/ui/Layout.module.css";
import { ROLE_LABELS } from "../../lib/access";
import { ACCOUNT, NOTIFICATION_PREFERENCES } from "../../mocks/settings";
import { ReadOnlyFields } from "./ReadOnlyFields";
import styles from "./settings.module.css";

export function AccountPage() {
  const { session } = useAuth();
  return (
    <div className={layout.split}>
      <Card title="Account">
        <ReadOnlyFields
          fields={[
            ...ACCOUNT,
            ["Role", session ? ROLE_LABELS[session.role] : ""],
          ]}
        />
        <p className="caption">
          Demo access: only the role is real, the other details are sample data.
        </p>
      </Card>
      <Card title="Notifications">
        <p className="caption">
          Notification preferences are unavailable in this prototype.
        </p>
        <ul>
          {NOTIFICATION_PREFERENCES.map((preference) => (
            <li key={preference.label}>
              <label className={styles.row}>
                <span>
                  {preference.label}
                  <span className={styles.note}>{preference.channel}</span>
                </span>
                <input
                  type="checkbox"
                  role="switch"
                  className={styles.switch}
                  defaultChecked={preference.on}
                  disabled
                />
              </label>
            </li>
          ))}
        </ul>
      </Card>
    </div>
  );
}
