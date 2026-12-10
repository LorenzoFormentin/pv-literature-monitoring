import { Loading } from "../../components/ui/Loading";
import { useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  describe,
  type ClinicalDraft,
  type DraftEdit,
} from "../../api/client";
import { Button, ButtonLink } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { ErrorText } from "../../components/ui/ErrorText";
import { TextArea, TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import { caseNumber } from "../../lib/caseList";
import { ClinicalDraftFields } from "./ClinicalDraftFields";
import { ClinicalApproval } from "./ClinicalApproval";
import styles from "./cases.module.css";

const citations = {
  title: "Title",
  authors: "Authors (one per line)",
  journal: "Journal",
  year: "Year",
  volume: "Volume",
  pages: "Pages",
  doi: "DOI",
  citation_url: "Citation link",
} as const;
type CitationKey = keyof typeof citations;

function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === "stale_version")
      return "Another operator saved this draft. Your edits are still on this page.";
    if (error.code === "duplicate_review_blocked")
      return "A possible duplicate needs review before you can save.";
    if (error.code === "terminal_state")
      return "This case is closed for editing.";
  }
  return describe(error);
}

export function RealDraftPage({ id }: { id: string }) {
  const [draft, setDraft] = useState<ClinicalDraft>();
  const [fields, setFields] = useState<NonNullable<DraftEdit["fields"]>>({});
  const [citation, setCitation] = useState<
    Partial<Record<CitationKey, string>>
  >({});
  const [failure, setFailure] = useState("");
  const [conflict, setConflict] = useState<string>();
  const [saving, setSaving] = useState(false);
  const pending = useRef<{ payload: string; key: string } | null>(null);
  const submitting = useRef(false);

  useEffect(() => {
    let active = true;
    void api.caseDraft(id).then(
      (value) => {
        if (active) setDraft(value);
      },
      (error: unknown) => {
        if (active) setFailure(message(error));
      },
    );
    return () => {
      active = false;
    };
  }, [id]);

  function payloadFor(current: ClinicalDraft): DraftEdit {
    const overrides = Object.fromEntries(
      Object.entries(citation).map(([key, value]) => [
        key,
        !value.trim()
          ? null
          : key === "authors"
            ? value
                .split("\n")
                .map((name) => name.trim())
                .filter(Boolean)
            : key === "year"
              ? Number(value)
              : value,
      ]),
    );
    return {
      expected_version: current.version,
      fields,
      citation: overrides,
    };
  }

  async function save(current: ClinicalDraft) {
    if (submitting.current) return;
    const body = payloadFor(current);
    const payload = JSON.stringify(body);
    if (pending.current?.payload !== payload)
      pending.current = { payload, key: crypto.randomUUID() };
    submitting.current = true;
    setSaving(true);
    setFailure("");
    setConflict(undefined);
    try {
      setDraft(await api.saveCaseDraft(id, pending.current.key, body));
      setFields({});
      setCitation({});
      pending.current = null;
    } catch (error) {
      setFailure(message(error));
      if (error instanceof ApiError) setConflict(error.code);
    } finally {
      submitting.current = false;
      setSaving(false);
    }
  }

  return (
    <>
      <PageHeader
        title={`Draft report · ${caseNumber(Number(id))}`}
        back={{ to: `/adverse-events/${id}`, label: "Case detail" }}
      />
      {failure && <ErrorText>{failure}</ErrorText>}
      {conflict === "duplicate_review_blocked" && (
        <ButtonLink to={`/duplicates/${id}`}>Review duplicates</ButtonLink>
      )}
      {conflict === "stale_version" && (
        <Button
          onClick={() =>
            void api.caseDraft(id).then(
              (fresh) => {
                setDraft(fresh);
                setConflict(undefined);
                setFailure(
                  "Latest saved version loaded. Review it before applying your preserved edits.",
                );
              },
              (error: unknown) => setFailure(message(error)),
            )
          }
        >
          Load latest saved version
        </Button>
      )}
      {!draft && !failure && <Loading />}
      {draft && (
        <form
          className={layout.stack}
          onSubmit={(event) => {
            event.preventDefault();
            void save(draft);
          }}
        >
          <fieldset disabled={saving} className={styles.draftForm}>
            <Card title="Article">
              <p className="caption">
                Found date (day zero): {draft.case.day_zero}
              </p>
              <div className={styles.section}>
                {(Object.keys(citations) as CitationKey[]).map((key) => {
                  const original = draft.citation[key];
                  const Input = key === "authors" ? TextArea : TextField;
                  return (
                    <Input
                      key={key}
                      label={citations[key]}
                      value={
                        citation[key] ??
                        (Array.isArray(original)
                          ? original.join("\n")
                          : String(original ?? ""))
                      }
                      onChange={(event) => {
                        const value = event.target.value;
                        setCitation((current) => ({
                          ...current,
                          [key]: value,
                        }));
                      }}
                    />
                  );
                })}
              </div>
              <details>
                <summary>Original citation</summary>
                <p>{draft.citation_original.title}</p>
                <p>{draft.citation_original.authors?.join(", ")}</p>
                <p>{draft.citation_original.doi}</p>
              </details>
            </Card>
            <ClinicalDraftFields
              draft={draft}
              edits={fields}
              onEdit={(key, edit) =>
                setFields((current) => ({ ...current, [key]: edit }))
              }
            />
            <div className={layout.actions}>
              {draft.saved_at && (
                <span role="status">
                  Saved{" "}
                  {new Date(draft.saved_at).toLocaleString("en-GB", {
                    timeZone: "UTC",
                  })}{" "}
                  UTC
                </span>
              )}
              <Button type="submit">{saving ? "Saving…" : "Save draft"}</Button>
            </div>
          </fieldset>
          {draft.can_approve && (
            <ClinicalApproval
              id={id}
              draft={payloadFor(draft)}
              disabled={saving}
            />
          )}
        </form>
      )}
    </>
  );
}
