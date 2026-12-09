import { useState, type FormEvent } from "react";
import { Button } from "../../components/ui/Button";
import { Card } from "../../components/ui/Card";
import { SelectField, TextArea, TextField } from "../../components/ui/Field";
import layout from "../../components/ui/Layout.module.css";
import {
  supportPages,
  validateSupport,
  type SupportDraft,
  type SupportErrors,
} from "../../lib/supportTicket";
import styles from "./Help.module.css";
import { useSupportRequest } from "./useSupportRequest";

const initial: SupportDraft = {
  subject: "",
  page: "Adverse events",
  description: "",
};

export function ReportProblem({ superadmin }: { superadmin: boolean }) {
  const [draft, setDraft] = useState(initial);
  const [errors, setErrors] = useState<SupportErrors>({});
  const { send, busy, error, uncertain, receipt, clearReceipt } =
    useSupportRequest(superadmin ? "superadmin" : "user");
  const pages = superadmin ? [...supportPages, "Settings"] : supportPages;

  function submit(form: HTMLFormElement, newTicket = false) {
    if (busy || (uncertain && !newTicket)) return;
    const next = validateSupport(draft);
    setErrors(next);
    if (next.subject || next.description) {
      form
        .querySelector<HTMLElement>(
          next.subject ? "#support-subject" : "#support-description",
        )
        ?.focus();
      return;
    }
    void send(draft, newTicket);
  }

  return (
    <Card title="Report a problem">
      {receipt ? (
        <div className={styles.receipt}>
          <div role="status">
            <strong>Support request recorded</strong>
            <p>{receipt.ticket_id}</p>
            <p>
              We recorded your request. Email processing happens separately.
            </p>
          </div>
          <div className={layout.actions}>
            <Button
              onClick={() => {
                setDraft(initial);
                clearReceipt();
              }}
            >
              New request
            </Button>
          </div>
        </div>
      ) : (
        <form
          className={styles.form}
          onSubmit={(event: FormEvent<HTMLFormElement>) => {
            event.preventDefault();
            submit(event.currentTarget);
          }}
          autoComplete="off"
          noValidate
          aria-busy={busy}
        >
          <div>
            <TextField
              id="support-subject"
              label="Subject"
              required
              readOnly={busy}
              value={draft.subject}
              onChange={(event) =>
                setDraft({ ...draft, subject: event.target.value })
              }
              aria-invalid={Boolean(errors.subject)}
              aria-describedby={
                errors.subject ? "support-subject-error" : undefined
              }
              placeholder="e.g. Draft report missing the dose"
            />
            {errors.subject && (
              <p id="support-subject-error" className={styles.error}>
                {errors.subject}
              </p>
            )}
          </div>
          <SelectField
            label="Page"
            required
            disabled={busy}
            value={draft.page}
            onChange={(event) =>
              setDraft({
                ...draft,
                page: event.target.value as SupportDraft["page"],
              })
            }
          >
            {pages.map((page) => (
              <option key={page}>{page}</option>
            ))}
          </SelectField>
          <div>
            <TextArea
              id="support-description"
              label="Description"
              required
              readOnly={busy}
              value={draft.description}
              onChange={(event) =>
                setDraft({ ...draft, description: event.target.value })
              }
              aria-invalid={Boolean(errors.description)}
              aria-describedby={
                errors.description
                  ? "support-privacy support-description-error"
                  : "support-privacy"
              }
              placeholder="Describe what happened and what you expected."
            />
            {errors.description && (
              <p id="support-description-error" className={styles.error}>
                {errors.description}
              </p>
            )}
          </div>
          <p id="support-privacy" className={styles.warning}>
            Do not include patient data in your message. Technical support only.
            Leave out clinical information, credentials, tokens and other
            confidential content.
          </p>
          {error && (
            <p role="alert" className={styles.error}>
              {error}
            </p>
          )}
          {uncertain && (
            <p className="caption">
              Starting a new request may create another ticket. The previous
              request may already be recorded.
            </p>
          )}
          <div className={layout.actions}>
            {uncertain && (
              <Button
                disabled={busy}
                onClick={() => void send(uncertain.draft)}
              >
                Retry previous request
              </Button>
            )}
            {uncertain ? (
              <Button
                variant="primary"
                disabled={busy}
                onClick={(event) => {
                  const form = event.currentTarget.form;
                  if (form) submit(form, true);
                }}
              >
                Send as new request
              </Button>
            ) : (
              <Button type="submit" variant="primary" disabled={busy}>
                {busy ? "Sending…" : "Send report"}
              </Button>
            )}
          </div>
        </form>
      )}
    </Card>
  );
}
