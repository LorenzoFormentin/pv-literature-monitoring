import type { IconName } from "../components/ui/Icon";

export const NOTIFICATIONS: {
  icon: IconName;
  title: string;
  detail: string;
  unread: boolean;
}[] = [
  {
    icon: "activity",
    title: "New possible adverse case",
    detail: "AE-0031 · neurovaline · skin rash · 5 min ago",
    unread: true,
  },
  {
    icon: "git-compare",
    title: "Possible duplicate found",
    detail: "AE-0029 may match AE-0014 · 1 h ago",
    unread: true,
  },
  {
    icon: "globe",
    title: "Source check failed",
    detail: "Journal B · access to the issue failed · today 07:01",
    unread: true,
  },
  {
    icon: "calendar",
    title: "Record open for 10 days",
    detail: "AE-0021 · day zero 20 Nov · yesterday",
    unread: false,
  },
  {
    icon: "settings",
    title: "Model criteria v1.3 approved",
    detail: "By L. Neri · 28 Nov",
    unread: false,
  },
];
