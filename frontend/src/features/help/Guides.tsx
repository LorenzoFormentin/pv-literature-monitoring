import { useState } from "react";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { guides } from "./guideCatalog";
import styles from "./Help.module.css";

export function Guides() {
  const [opened, setOpened] = useState<string>();
  const { rows, toolbar } = useFilters([...guides], "Search guides…", (guide) =>
    [guide.title, guide.summary, ...guide.steps].join(" "),
  );

  return (
    <Card title="Guides">
      <Toolbar search={toolbar.search} fullWidthSearch />
      {rows.length === 0 && (
        <p className="caption">No guides match your search.</p>
      )}
      <ul className={styles.guides}>
        {rows.map((guide) => {
          const expanded = opened === guide.id;
          const panel = `help-guide-${guide.id}`;
          return (
            <li key={guide.id} className={styles.guide}>
              <button
                type="button"
                className={styles.guideButton}
                aria-expanded={expanded}
                aria-controls={panel}
                onClick={() => setOpened(expanded ? undefined : guide.id)}
              >
                <span>
                  {guide.title}
                  <span className={styles.summary}>{guide.summary}</span>
                </span>
                <Icon name={expanded ? "chevron-down" : "chevron-right"} />
              </button>
              <ol id={panel} className={styles.steps} hidden={!expanded}>
                {guide.steps.map((step) => (
                  <li key={step}>{step}</li>
                ))}
              </ol>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}
