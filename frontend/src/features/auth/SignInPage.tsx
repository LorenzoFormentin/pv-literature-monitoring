import { Navigate, useLocation } from "react-router";
import { useAuth } from "../../auth/context";
import { Logo } from "../../components/layout/Brand";
import { Card } from "../../components/ui/Card";
import { returnPath } from "../../lib/access";
import { SignInForm } from "./SignInForm";
import styles from "./SignInPage.module.css";

export function SignInPage() {
  const { session } = useAuth();
  const location = useLocation();
  if (session)
    return <Navigate to={returnPath(location.state?.from)} replace />;
  return (
    <main className={styles.page}>
      <div className={styles.column}>
        <Card>
          <div>
            <Logo />
          </div>
          <h1>Sign in to Literature Monitoring</h1>
          <p className="muted">
            Monitoring of local medical literature for pharmacovigilance.
          </p>
          <SignInForm />
          <p className="caption">You only see the areas your role allows.</p>
        </Card>
        <p className="caption">Demo environment</p>
      </div>
    </main>
  );
}
