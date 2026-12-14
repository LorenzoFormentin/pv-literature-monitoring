import { useCallback, useEffect, useRef, useState } from "react";
import {
  api,
  ApiError,
  describe,
  type ClinicalDraft,
  type DraftEdit,
} from "../../../api/client";
import { toPayload, type Edits, type FieldEdit } from "../../../lib/caseDraft";
import {
  citationPayload,
  type CitationEdits,
  type CitationKey,
} from "../../../lib/citation";
import type { PassageInfo } from "../../../lib/caseDetail";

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

/** The report draft with its unsaved edits. Saving is always an explicit action (ADR 0023). */
export function useDraft(id: string) {
  const [draft, setDraft] = useState<ClinicalDraft>();
  const [passages, setPassages] = useState<PassageInfo[]>([]);
  const [fields, setFields] = useState<Edits>({});
  const [citation, setCitation] = useState<CitationEdits>({});
  const [failure, setFailure] = useState("");
  const [conflict, setConflict] = useState<string>();
  const [saving, setSaving] = useState(false);
  const pending = useRef<{ payload: string; key: string } | null>(null);
  const submitting = useRef(false);
  const dirty = Object.keys(fields).length + Object.keys(citation).length > 0;

  useEffect(() => {
    let active = true;
    void Promise.all([api.caseDraft(id), api.caseDetail(Number(id))]).then(
      ([value, detail]) => {
        if (!active) return;
        setDraft(value);
        setPassages(detail.passages);
      },
      (error: unknown) => {
        if (active) setFailure(message(error));
      },
    );
    return () => {
      active = false;
    };
  }, [id]);

  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty]);

  const payload: DraftEdit | undefined = draft && {
    expected_version: draft.version,
    fields: toPayload(fields),
    citation: citationPayload(citation),
  };

  async function save() {
    if (!payload || submitting.current) return;
    const text = JSON.stringify(payload);
    if (pending.current?.payload !== text)
      pending.current = { payload: text, key: crypto.randomUUID() };
    submitting.current = true;
    setSaving(true);
    setFailure("");
    setConflict(undefined);
    try {
      setDraft(await api.saveCaseDraft(id, pending.current.key, payload));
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

  async function loadLatest() {
    try {
      setDraft(await api.caseDraft(id));
      setConflict(undefined);
      setFailure(
        "Latest saved version loaded. Review it before applying your preserved edits.",
      );
    } catch (error) {
      setFailure(message(error));
    }
  }

  return {
    draft,
    passages,
    fields,
    citation,
    payload,
    dirty,
    saving,
    failure,
    conflict,
    save,
    loadLatest,
    editField: useCallback(
      (key: string, edit: FieldEdit) =>
        setFields((current) => ({ ...current, [key]: edit })),
      [],
    ),
    editCitation: useCallback(
      (key: CitationKey, value: string) =>
        setCitation((current) => ({ ...current, [key]: value })),
      [],
    ),
  };
}
