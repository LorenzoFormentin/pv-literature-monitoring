import { Badge } from "../../components/ui/Badge";
import { PendingButton } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import layout from "../../components/ui/Layout.module.css";
import { CRITERIA, VERSIONS } from "../../mocks/settings";
import { ReadOnlyFields } from "./ReadOnlyFields";
import styles from "./settings.module.css";

export function CriteriaPage() {
  return (
    <>
      <div className={layout.actions}>
        <PendingButton icon="git-compare">Compare versions</PendingButton>
        <PendingButton variant="primary">Propose change</PendingButton>
      </div>
      <div className={layout.split}>
        <Card
          title="Active version"
          aside={<Badge tone="success">v1.3 · active</Badge>}
        >
          <ReadOnlyFields fields={CRITERIA} />
          {/* TODO(info-mancante): screening exclusion criteria and priority rules are not defined. */}
        </Card>
        <Card title="Versions">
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
    </>
  );
}
