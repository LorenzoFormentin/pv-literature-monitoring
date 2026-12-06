import { Banner } from "../../components/ui/Banner";
import layout from "../../components/ui/Layout.module.css";
import { noticeText, type Notice } from "../../lib/dashboard";

/** What the system already knows and the operator should see: one line each (ADR 0018). */
export function Notices({ notices }: { notices: Notice[] }) {
  if (notices.length === 0) return null;
  return (
    <div className={layout.stack}>
      {notices.map((notice) => (
        <Banner key={notice.code} tone={notice.level}>
          {noticeText(notice)}
        </Banner>
      ))}
    </div>
  );
}
