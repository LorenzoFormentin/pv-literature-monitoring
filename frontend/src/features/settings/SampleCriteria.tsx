import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import layout from "../../components/ui/Layout.module.css";
import { CRITERIA, VERSIONS } from "../../mocks/settings";
import { ReadOnlyFields } from "./ReadOnlyFields";
import styles from "./settings.module.css";

/** Sample data: the screening reads versioned files (ADR 0014); showing and approving versions has no Figma flow yet. */
export function SampleCriteria() {
  const sample = <Badge tone="warning">Sample data</Badge>;
  return (
    <div className={layout.split}>
      <Card title="Active version" aside={sample}>
        <ReadOnlyFields fields={CRITERIA} />
        {/* TODO(info-mancante): screening exclusion criteria and priority rules are not defined. */}
      </Card>
      <Card title="Versions" aside={sample}>
        <ul>
          {VERSIONS.map((version) => (
            <li key={version.name} className={styles.row}>
              <span>
                {version.name}
                <span className={styles.note}>{version.note}</span>
              </span>
              <Badge tone={version.tone}>{version.state}</Badge>
            </li>
          ))}
        </ul>
        <p className="caption">
          A version goes live only after testing on the gold standard and
          approval by a second reviewer.
        </p>
      </Card>
    </div>
  );
}
