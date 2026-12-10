import { useState } from "react";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { Loading } from "../../components/ui/Loading";
import { Notice } from "../../components/ui/Notice";
import { PageHeader } from "../../components/ui/PageHeader";
import { caseTitle } from "../../lib/caseDetail";
import { currentField, isMissing } from "../../lib/caseDraft";
import { caseNumber } from "../../lib/caseList";
import { ClinicalApproval } from "./ClinicalApproval";
import { CaseHeader } from "./detail/CaseHeader";
import { ArticleSection } from "./draft/ArticleSection";
import styles from "./draft/draft.module.css";
import { FormField } from "./draft/FormField";
import { SaveState } from "./draft/SaveState";
import { useDraft } from "./draft/useDraft";

export function RealDraftPage({ id }: { id: string }) {
  const form = useDraft(id);
  const [attested, setAttested] = useState(false);
  const { draft, fields, failure, conflict, saving } = form;
  const back = { to: `/adverse-events/${id}`, label: "Case detail" };

  if (!draft || !form.payload)
    return (
      <>
        <PageHeader
          title={`Report draft · ${caseNumber(Number(id))}`}
          back={back}
        />
        {failure ? <ErrorText>{failure}</ErrorText> : <Loading />}
      </>
    );

  const text = (key: string) => {
    const field = draft.fields.find((f) => f.key === key);
    return field ? currentField(field, fields[key]).value : "";
  };
  const sections = [...new Set(draft.fields.map((f) => f.definition.section))];
  const missing = draft.fields
    .filter((f) => isMissing(f, fields[f.key]))
    .map((f) => `${f.definition.label} is empty`);
  const saveButton = (
    <Button disabled={saving} onClick={() => void form.save()}>
      {saving ? "Saving…" : "Save draft"}
    </Button>
  );

  return (
    <>
      <CaseHeader
        record={draft.case}
        back={back}
        title={`Report draft: ${caseTitle(
          text("active_substance"),
          text("meddra_preferred_term") || text("reported_term"),
          caseNumber(Number(id)),
        )}`}
        actions={
          <SaveState
            saving={saving}
            dirty={form.dirty}
            savedAt={draft.saved_at}
          />
        }
      />
      <Notice title="Pre-filled by the agent" tone="info">
        Open the source under each field to check it, then save to keep your
        changes.
      </Notice>
      <ErrorText>{failure}</ErrorText>
      {conflict === "duplicate_review_blocked" && (
        <ButtonLink to={`/duplicates/${id}`}>Review duplicates</ButtonLink>
      )}
      {conflict === "stale_version" && (
        <Button onClick={() => void form.loadLatest()}>
          Load latest saved version
        </Button>
      )}
      <div className={styles.grid}>
        <fieldset disabled={saving} className={styles.column}>
          <ArticleSection
            draft={draft}
            edits={form.citation}
            onEdit={(key, value) => {
              setAttested(false);
              form.editCitation(key, value);
            }}
          />
          {/* TODO(info-mancante): sections and fields come from the provisional schema. */}
          {sections.map((section) => (
            <Card key={section} title={section}>
              <div className={styles.formGrid}>
                {draft.fields
                  .filter((f) => f.definition.section === section)
                  .map((field) => (
                    <FormField
                      key={field.key}
                      field={field}
                      edit={fields[field.key]}
                      passages={form.passages}
                      onEdit={(edit) => {
                        // A changed value takes back the "reviewed" tick.
                        setAttested(false);
                        form.editField(field.key, edit);
                      }}
                    />
                  ))}
              </div>
            </Card>
          ))}
        </fieldset>
        <aside className={styles.sticky} aria-label="Approval">
          {draft.can_approve ? (
            <ClinicalApproval
              id={id}
              draft={form.payload}
              disabled={saving}
              missing={missing}
              attested={attested}
              onAttested={setAttested}
            >
              {saveButton}
            </ClinicalApproval>
          ) : (
            <Card title="Approval">
              <p className="muted">
                Approval is switched off in this environment. You can still save
                the draft.
              </p>
              {saveButton}
            </Card>
          )}
        </aside>
      </div>
    </>
  );
}
