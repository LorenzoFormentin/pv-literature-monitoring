import { Outlet } from "react-router";
import { useAuth } from "../../auth/context";
import { PageHeader } from "../../components/ui/PageHeader";
import { NavTabs } from "../../components/ui/Tabs";
import { settingsTabs } from "../../lib/access";

export function SettingsLayout() {
  const { session } = useAuth();
  if (!session) return null;
  return (
    <>
      <PageHeader
        title="Settings"
        description="Your account, the model criteria and the sources the crawler reads."
      />
      <NavTabs options={settingsTabs(session.role)} />
      <Outlet />
    </>
  );
}
