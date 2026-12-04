import { useState, type FormEvent } from "react";
import { ApiError, type LoginRequest } from "../../api/client";
import { useAuth } from "../../auth/context";
import { Button } from "../../components/ui/Button";
import { SelectField, TextField } from "../../components/ui/Field";
import { ROLE_LABELS } from "../../lib/access";
import { signInError } from "../../lib/signInError";
import styles from "./SignInPage.module.css";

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
      <SelectField
        label="Role"
        value={role}
        onChange={(e) => setRole(e.target.value as LoginRequest["role"])}
      >
        {Object.entries(ROLE_LABELS).map(([value, label]) => (
          <option key={value} value={value}>
            {label}
          </option>
        ))}
      </SelectField>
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
