import type { NotificationItem } from "../api/client";
import type { IconName } from "../components/ui/Icon";

const labels = {
  case_available: ["New case available", "activity"],
  case_reopened: ["Case available again", "activity"],
  duplicate_pending: ["Possible duplicate found", "git-compare"],
  source_errors: ["Source check errors", "globe"],
  search_failed: ["Search ended early", "globe"],
  report_available: ["Word report available", "file-text"],
  report_failed: ["Word report generation failed", "file-text"],
} satisfies Record<NotificationItem["kind"], [string, IconName]>;

const searchReasons = {
  source_access: "Source access failed",
  configuration: "Search configuration incomplete",
  no_products: "No monitored products configured",
  interrupted: "Search interrupted",
  other: "Search failed",
};

const caseStates = {
  to_be_reviewed: "To be reviewed",
  in_progress: "In progress",
  approved: "Approved",
};

const formatter = new Intl.DateTimeFormat("en-GB", {
  dateStyle: "medium",
  timeStyle: "short",
  timeZone: "UTC",
});

export function notificationDisplay(item: NotificationItem) {
  const [title, icon] = labels[item.kind];
  let detail = "";
  if (item.destination_state === "superseded") {
    detail = "No longer available from this notification";
  } else if (item.kind === "source_errors") {
    detail = [
      item.sources_failed && `${item.sources_failed} unavailable`,
      item.sources_partial && `${item.sources_partial} with partial errors`,
      item.sources_unrecorded &&
        `${item.sources_unrecorded} without a recorded result`,
    ]
      .filter(Boolean)
      .join(" · ");
  } else if (item.reason) {
    detail = searchReasons[item.reason];
  } else if (item.case_status) {
    detail = caseStates[item.case_status];
  } else if (item.destination?.kind === "duplicate") {
    detail =
      item.destination.level === "article" ? "Article pair" : "Case pair";
  }
  return {
    title,
    icon,
    detail,
    time: `${formatter.format(new Date(item.occurred_at))} UTC`,
  };
}

export function notificationPath(destination: NotificationItem["destination"]) {
  switch (destination?.kind) {
    case "case":
      return `/adverse-events/${destination.case_id}`;
    case "approved_case":
      return `/adverse-events/${destination.case_id}/approved`;
    case "duplicate":
      return `/duplicates/${destination.level}/${destination.candidate_id}`;
    case "dashboard":
      return "/";
  }
}
