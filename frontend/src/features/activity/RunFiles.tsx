import { Button } from "../../components/ui/Button";
import styles from "./Activity.module.css";
import { useRunExport } from "./useRunExport";

export function RunFiles({ run }: { run: number }) {
  const { busy, error, download } = useRunExport(run);
  return (
    <>
      <span className={styles.files}>
        {(["word", "json"] as const).map((format) => {
          const name = format === "word" ? "Word" : "JSON";
          return (
            <Button
              key={format}
              icon="download"
              disabled={Boolean(busy)}
              aria-label={`${name} export of search ${run}`}
              onClick={() => void download(format)}
            >
              {busy === format ? "Preparing…" : name}
            </Button>
          );
        })}
      </span>
      {error && <p role="alert">{error}</p>}
    </>
  );
}
