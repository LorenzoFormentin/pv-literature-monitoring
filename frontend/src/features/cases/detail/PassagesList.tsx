import { Card } from "../../../components/ui/Card";
import { Icon, type IconName } from "../../../components/ui/Icon";
import {
  citedBy,
  kindOf,
  pagesLabel,
  passageId,
  type CaseDetail,
  type Kind,
  type PassageInfo,
} from "../../../lib/caseDetail";
import { Highlighted } from "../Highlighted";
import styles from "../passage.module.css";

const TAGS: Record<Kind, [string, IconName]> = {
  patient: ["Patient", "user"],
  substance: ["Substance", "pill"],
  event: ["Event", "pulse"],
  source: ["Source", "file-text"],
};

function Passage({
  passage,
  detail,
}: {
  passage: PassageInfo;
  detail: CaseDetail;
}) {
  const cited = detail.fields.filter((f) => passage.used_by.includes(f.key));
  const kinds = [...new Set(cited.map((f) => kindOf(f.section)))];
  const terms = cited.flatMap((f): [string, Kind][] =>
    f.value ? [[f.value, kindOf(f.section)]] : [],
  );
  return (
    <figure id={passageId(passage.number)} className={styles.passage}>
      <figcaption className={styles.head}>
        <span className={styles.tags}>
          {kinds.map((kind) => (
            <span key={kind} className={styles.tag}>
              <span className={`${styles.swatch} ${styles[kind]}`}>
                <Icon name={TAGS[kind][1]} />
              </span>
              {TAGS[kind][0]}
            </span>
          ))}
        </span>
        <span className={styles.chip} title={citedBy(passage, detail.fields)}>
          <Icon name="link" />
          {pagesLabel(passage.pages, passage.block_index)}
        </span>
      </figcaption>
      <blockquote>
        “<Highlighted text={passage.text} terms={terms} />”
      </blockquote>
    </figure>
  );
}

/** The sentences of the article the case comes from, with the extracted values marked. */
export function PassagesList({ detail }: { detail: CaseDetail }) {
  return (
    <Card title="Relevant passages">
      {detail.passages.length === 0 && (
        <p className="muted">No passage is cited: no field has a value.</p>
      )}
      {detail.passages.map((passage) => (
        <Passage key={passage.number} passage={passage} detail={detail} />
      ))}
    </Card>
  );
}
