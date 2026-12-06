import { api } from "../../api/client";
import { Badge } from "../../components/ui/Badge";
import { RowLink, TwoLine } from "../../components/ui/Cells";
import { DataTable, type Column } from "../../components/ui/DataTable";
import { authorLine, journalName, type ArticleRow } from "../../lib/caseList";
import { STATUS_LABELS, type CaseStatus } from "../../lib/cases";
import { formatDay } from "../../lib/format";
import styles from "./cases.module.css";
import { ListStatus } from "./ListStatus";
import { ListToolbar } from "./ListToolbar";
import { Scope } from "./Scope";
import { useCaseList } from "./useCaseList";

const SHOWN: [CaseStatus, "accent" | "info" | "success"][] = [
  ["to_be_reviewed", "accent"],
  ["in_progress", "info"],
  ["approved", "success"],
];
const openArticle = (a: ArticleRow) =>
  `/adverse-events?view=event&article_id=${a.article_id}`;

function Statuses({ article }: { article: ArticleRow }) {
  return (
    <span className={styles.badges}>
      {SHOWN.filter(([status]) => article.statuses[status]).map(
        ([status, tone]) => (
          <Badge key={status} tone={tone}>
            {article.statuses[status]} {STATUS_LABELS[status].toLowerCase()}
          </Badge>
        ),
      )}
    </span>
  );
}

const COLUMNS: Column<ArticleRow>[] = [
  {
    header: "Article",
    sortKey: "title",
    cell: (a) => (
      <TwoLine
        to={openArticle(a)}
        main={a.title}
        sub={authorLine(a.authors, a.year)}
      />
    ),
  },
  {
    header: "Journal",
    sortKey: "journal",
    cell: (a) => journalName(a.journal_name),
  },
  { header: "Events", sortKey: "events", cell: (a) => a.events },
  { header: "Status of events", cell: (a) => <Statuses article={a} /> },
  {
    header: "Latest day zero",
    sortKey: "latest_day_zero",
    cell: (a) => (
      <span className={styles.nowrap}>{formatDay(a.latest_day_zero)}</span>
    ),
  },
  {
    header: "",
    cell: (a) => <RowLink to={openArticle(a)} label={`Open ${a.title}`} />,
  },
];

export function ArticlesView() {
  const { params, data, error, server, reload } = useCaseList(
    "article",
    api.caseArticles,
  );
  return (
    <>
      <Scope
        params={params}
        view="article"
        journal={data?.items[0]?.journal_name}
      />
      <ListToolbar placeholder="Search by title, author or journal…" />
      <ListStatus
        loaded={Boolean(data)}
        error={error}
        onRetry={() => void reload()}
      />
      {data && (
        <DataTable
          columns={COLUMNS}
          rows={data.items}
          rowKey={(a) => String(a.article_id)}
          summary={`Showing ${data.items.length} of ${data.total} articles`}
          empty="No articles match."
          server={server}
        />
      )}
    </>
  );
}
