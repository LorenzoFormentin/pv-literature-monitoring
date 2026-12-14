import { useState, type FormEvent } from "react";
import { ApiError, type LoginRequest } from "../../api/client";
import { useAuth } from "../../auth/context";
import { Button } from "../../components/ui/Button";
import { TextField } from "../../components/ui/Field";
import { ROLE_LABELS } from "../../lib/access";
import { signInError } from "../../lib/signInError";
import styles from "./SignInPage.module.css";

const ROLE_HINTS: Record<LoginRequest["role"], string> = {
  user: "Review cases and duplicates, see the activity log.",
  superadmin: "Everything a User does, plus model criteria and sources.",
};

export function SignInForm() {
  const { signIn } = useAuth();
  const [passphrase, setPassphrase] = useState("");
  const [role, setRole] = useState<LoginRequest["role"]>("user");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await signIn({ passphrase, role });
    } catch (failure) {
      setError(
        signInError(failure instanceof ApiError ? failure.status : undefined),
      );
      setBusy(false);
    }
  }

  return (
    <form className={styles.form} onSubmit={submit}>
      <TextField
        label="Passphrase"
        type="password"
        autoComplete="current-password"
        required
        value={passphrase}
        onChange={(e) => setPassphrase(e.target.value)}
      />
      <fieldset className={styles.roles}>
        <legend>Role</legend>
        {Object.entries(ROLE_LABELS).map(([value, label]) => (
          <label key={value} className={styles.role}>
            <input
              type="radio"
              name="role"
              value={value}
              checked={role === value}
              onChange={() => setRole(value as LoginRequest["role"])}
            />
            <span>
              <span className={styles.roleName}>{label}</span>
              <span className="muted">
                {ROLE_HINTS[value as LoginRequest["role"]]}
              </span>
            </span>
          </label>
        ))}
      </fieldset>
      {error && (
        <p role="alert" className={styles.error}>
          {error}
        </p>
      )}
      <Button type="submit" variant="primary" disabled={busy}>
        Sign in
      </Button>
    </form>
  );
}
