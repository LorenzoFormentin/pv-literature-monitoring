import { useState } from "react";
import { api, type SourceInfo } from "../../api/client";
import { Button } from "../../components/ui/Button";
import { DataTable } from "../../components/ui/DataTable";
import { ErrorText } from "../../components/ui/ErrorText";
import layout from "../../components/ui/Layout.module.css";
import { Toolbar } from "../../components/ui/Toolbar";
import { useFilters } from "../../components/useFilters";
import { useResource } from "../../components/useResource";
import {
  ACCESS_TYPE_LABELS,
  labelOf,
  lastCheck,
  SOURCE_TYPE_LABELS,
} from "../../lib/settings";
import { sourceColumns } from "./sourceColumns";
import { SourceDialog } from "./SourceDialog";

// TODO(info-mancante): no Figma screen for adding or editing a source; provisional structure.
export function SourcesPage() {
  const { data, error, reload } = useResource(api.sources);
  // undefined: closed. null: a new source.
  const [editing, setEditing] = useState<SourceInfo | null>();
  const sources = data ?? [];
  const { rows, toolbar } = useFilters(
    sources,
    "Search sources…",
    (s) => `${s.name} ${s.url ?? ""}`,
    [
      { label: "Type", of: (s) => labelOf(SOURCE_TYPE_LABELS, s.source_type) },
      {
        label: "Access",
        of: (s) => labelOf(ACCESS_TYPE_LABELS, s.access_type),
      },
      { label: "Last check", of: (s) => lastCheck(s.last_checked_at) },
    ],
  );
  const saved = () => {
    setEditing(undefined);
    void reload();
  };
  return (
    <>
      <div className={layout.actions}>
        <Button variant="primary" icon="plus" onClick={() => setEditing(null)}>
          Add source
        </Button>
      </div>
      <ErrorText>{error}</ErrorText>
      <Toolbar {...toolbar} />
      <DataTable
        columns={sourceColumns(setEditing)}
        rows={rows}
        rowKey={(s) => String(s.id)}
        empty={data ? "No sources to show." : "Loading…"}
        summary={`Showing ${rows.length} of ${sources.length} sources`}
      />
      <p className="caption">
        Only active sources are searched. A source is never deleted: deactivate
        it instead. Source checks arrive with a later release.
      </p>
      {editing !== undefined && (
        <SourceDialog
          source={editing}
          onSaved={saved}
          onClose={() => setEditing(undefined)}
        />
      )}
    </>
  );
}
