import { Card } from "../../components/ui/Card";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { GUIDES } from "../../mocks/help";
import styles from "../settings/settings.module.css";

export function Guides() {
  const { rows, toolbar } = useFilters(GUIDES, "Search guides…", (guide) =>
    guide.join(" "),
  );
  return (
    <Card title="Guides">
      <Toolbar search={toolbar.search} />
      <ul>
        {rows.map(([title, topics]) => (
          <li key={title} className={styles.row}>
            <span>
              {title}
              <span className={styles.note}>{topics}</span>
            </span>
          </li>
        ))}
      </ul>
      <p className="caption">The content of the guides is not available yet.</p>
    </Card>
  );
}
