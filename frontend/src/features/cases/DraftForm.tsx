import { Badge } from "../../components/ui/Badge";
import { Card } from "../../components/ui/Card";
import { TextField } from "../../components/ui/Field";
import { DRAFT_SECTIONS } from "../../mocks/caseSchema";
import styles from "./cases.module.css";

/** Fields come from a schema: changing the case form does not mean changing this component. */
export function DraftForm() {
  return (
    <Card title="Draft report" aside={<Badge tone="info">In progress</Badge>}>
      {DRAFT_SECTIONS.map((section) => (
        <fieldset key={section.title} className={styles.section}>
          <legend className={styles.legend}>{section.title}</legend>
          {section.fields.map((field) => (
            <div
              key={field.label}
              className={field.wide ? styles.wide : undefined}
            >
              <TextField label={field.label} defaultValue={field.value} />
            </div>
          ))}
        </fieldset>
      ))}
    </Card>
  );
}
