import { ButtonLink } from "../components/ui/Button";
import { PageHeader } from "../components/ui/PageHeader";

export function NotFoundPage({ what = "This page" }: { what?: string }) {
  return (
    <PageHeader
      title="Not found"
      description={`${what} does not exist.`}
      actions={<ButtonLink to="/">Go to the dashboard</ButtonLink>}
    />
  );
}
