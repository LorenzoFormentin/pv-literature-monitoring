import { Navigate, useLocation } from "react-router";
import { useAuth } from "../../auth/context";
import { Brand } from "../../components/layout/Brand";
import { Card } from "../../components/ui/Card";
import { Icon } from "../../components/ui/Icon";
import { returnPath } from "../../lib/access";
import { SignInForm } from "./SignInForm";
import styles from "./SignInPage.module.css";

const PROMISES = [
  ["search", "The agent searches and reads local journals"],
  ["link", "Each extracted value shows page and passage"],
  ["shield", "A person approves or rejects every case"],
] as const;

export function SignInPage() {
  const { session } = useAuth();
  const location = useLocation();
  if (session)
    return <Navigate to={returnPath(location.state?.from)} replace />;
  return (
    <div className={styles.page}>
      <div className={styles.aside}>
        <Brand />
        <div className={styles.pitch}>
          <p className={styles.headline}>
            Every safety signal, traced to its sentence.
          </p>
          <ul className={styles.promises}>
            {PROMISES.map(([icon, text]) => (
              <li key={icon}>
                <Icon name={icon} />
                {text}
              </li>
            ))}
          </ul>
        </div>
        <p className={styles.foot}>
          Internal pharmacovigilance tool. Demo environment.
        </p>
      </div>
      <main className={styles.main}>
        <div className={styles.column}>
          <Card>
            <div>
              <h1>Sign in</h1>
              <p className="muted">
                Enter the team passphrase and choose a role.
              </p>
            </div>
            <SignInForm />
          </Card>
        </div>
      </main>
    </div>
  );
}
