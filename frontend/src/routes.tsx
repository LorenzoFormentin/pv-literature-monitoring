import { Navigate, type RouteObject } from "react-router";
import { RequireRole, RequireSession } from "./auth/guards";
import { AppLayout } from "./components/layout/AppLayout";
import { ActivityLogPage } from "./features/activity/ActivityLogPage";
import { SignInPage } from "./features/auth/SignInPage";
import { AdverseEventsPage } from "./features/cases/AdverseEventsPage";
import { ApproveDraftPage } from "./features/cases/ApproveDraftPage";
import { ApprovedPage } from "./features/cases/ApprovedPage";
import { CaseDetailPage } from "./features/cases/CaseDetailPage";
import { DashboardPage } from "./features/dashboard/DashboardPage";
import { RealCaseGuard } from "./features/cases/RealCaseGuard";
import { ComparePage } from "./features/duplicates/ComparePage";
import { DuplicatesPage } from "./features/duplicates/DuplicatesPage";
import { HelpPage } from "./features/help/HelpPage";
import { NotFoundPage } from "./features/NotFoundPage";
import { AccountPage } from "./features/settings/AccountPage";
import { CriteriaPage } from "./features/settings/CriteriaPage";
import { SettingsLayout } from "./features/settings/SettingsLayout";
import { SourcesPage } from "./features/settings/SourcesPage";

const settings: RouteObject = {
  path: "settings",
  element: <SettingsLayout />,
  children: [
    { index: true, element: <Navigate to="account" replace /> },
    { path: "account", element: <AccountPage /> },
    {
      element: <RequireRole role="superadmin" />,
      children: [
        { path: "criteria", element: <CriteriaPage /> },
        { path: "sources", element: <SourcesPage /> },
      ],
    },
  ],
};

export const routes: RouteObject[] = [
  { path: "/sign-in", element: <SignInPage /> },
  {
    element: <RequireSession />,
    children: [
      {
        element: <AppLayout />,
        children: [
          { index: true, path: "/", element: <DashboardPage /> },
          { path: "adverse-events", element: <AdverseEventsPage /> },
          { path: "adverse-events/:id", element: <CaseDetailPage /> },
          {
            path: "adverse-events/:id/approve",
            element: (
              <RealCaseGuard message="Approval and rejection arrive with T24.">
                <ApproveDraftPage />
              </RealCaseGuard>
            ),
          },
          {
            path: "adverse-events/:id/approved",
            element: (
              <RealCaseGuard message="Approval and rejection arrive with T24.">
                <ApprovedPage />
              </RealCaseGuard>
            ),
          },
          { path: "duplicates", element: <DuplicatesPage /> },
          {
            path: "duplicates/:id",
            element: (
              <RealCaseGuard message="The comparison of possible duplicates arrives with T23.">
                <ComparePage />
              </RealCaseGuard>
            ),
          },
          { path: "activity-log", element: <ActivityLogPage /> },
          settings,
          { path: "help", element: <HelpPage /> },
          { path: "*", element: <NotFoundPage /> },
        ],
      },
    ],
  },
];
