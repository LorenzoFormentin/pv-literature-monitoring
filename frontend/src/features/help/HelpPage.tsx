import { useAuth } from "../../auth/context";
import layout from "../../components/ui/Layout.module.css";
import { PageHeader } from "../../components/ui/PageHeader";
import { Guides } from "./Guides";
import { ReportProblem } from "./ReportProblem";

export function HelpPage() {
  const { session } = useAuth();
  return (
    <>
      <PageHeader
        title="Help"
        description="Guides for each step and a way to report a problem."
      />
      <div className={layout.split}>
        <Guides />
        <ReportProblem
          key={session?.role}
          superadmin={session?.role === "superadmin"}
        />
      </div>
    </>
  );
}
