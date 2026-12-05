import type { SourceInfo } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ExternalLink } from "../../components/ui/Cells";
import type { Column } from "../../components/ui/DataTable";
import {
  ACCESS_TYPE_LABELS,
  isWebAddress,
  labelOf,
  lastCheck,
  SOURCE_TYPE_LABELS,
} from "../../lib/settings";

function link(url: string | null) {
  if (!url) return "—";
  if (!isWebAddress(url)) return url;
  return (
    <ExternalLink href={url}>{url.replace(/^https?:\/\//i, "")}</ExternalLink>
  );
}

export function sourceColumns(
  onEdit: (source: SourceInfo) => void,
): Column<SourceInfo>[] {
  const type = (s: SourceInfo) => labelOf(SOURCE_TYPE_LABELS, s.source_type);
  const access = (s: SourceInfo) => labelOf(ACCESS_TYPE_LABELS, s.access_type);
  return [
    {
      header: "Source",
      sort: (s) => s.name,
      cell: (s) => <strong>{s.name}</strong>,
    },
    { header: "Type", sort: type, cell: type },
    { header: "Access link", cell: (s) => link(s.url) },
    {
      header: "Access",
      sort: access,
      cell: (s) => <Badge dot={false}>{access(s)}</Badge>,
    },
    {
      header: "Status",
      sort: (s) => (s.active ? 0 : 1),
      cell: (s) => (
        <Badge tone={s.active ? "success" : "neutral"}>
          {s.active ? "Active" : "Inactive"}
        </Badge>
      ),
    },
    {
      header: "Last check",
      sort: (s) => s.last_checked_at ?? "",
      cell: (s) => <Badge>{lastCheck(s.last_checked_at)}</Badge>,
    },
    {
      header: "Actions",
      cell: (s) => (
        <Button
          variant="ghost"
          aria-label={`Edit ${s.name}`}
          onClick={() => onEdit(s)}
        >
          Edit
        </Button>
      ),
    },
  ];
}
