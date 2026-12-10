import { Badge } from "../../../components/ui/Badge";
import { Card } from "../../../components/ui/Card";
import { DefinitionList } from "../../../components/ui/DefinitionList";
import { passageId, sectionsOf, type FieldInfo } from "../../../lib/caseDetail";
import styles from "../cases.module.css";

function References({ numbers }: { numbers: number[] }) {
  if (numbers.length === 0) return null;
  return (
    <span className={styles.refs}>
      {numbers.map((n) => (
        <a key={n} href={`#${passageId(n)}`} aria-label={`Go to passage ${n}`}>
          [{n}]
        </a>
      ))}
    </span>
  );
}

function Value({ field }: { field: FieldInfo }) {
  if (field.value === null) return <span className="muted">Not reported</span>;
  return (
    <span className={styles.value}>
      {field.value}
      <References numbers={field.passages} />
      {field.proposal && <Badge tone="info">Model proposal · to confirm</Badge>}
      {field.edited && (
        <>
          <Badge>Edited</Badge>
          <span className="caption">Model proposed: {field.ai_value}</span>
        </>
      )}
    </span>
  );
}

/** Not on the design of this page, kept closed so no value is hidden. Every field of the case form with its value and the passages it comes from. */
export function CaseDataCard({ fields }: { fields: FieldInfo[] }) {
  return (
    <Card title="Case data">
      <details>
        <summary>All extracted fields</summary>
        {/* TODO(info-mancante): the case fields are provisional (ADR 0015); sections come from the schema. */}
        {sectionsOf(fields).map((section) => (
          <section key={section.title} className={styles.dataSection}>
            <h3>{section.title}</h3>
            <DefinitionList
              items={section.fields.map((field) => [
                field.label,
                <Value key={field.key} field={field} />,
              ])}
            />
          </section>
        ))}
      </details>
    </Card>
  );
}
