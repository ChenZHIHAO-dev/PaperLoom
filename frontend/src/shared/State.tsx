import { BookOpen, LoaderCircle, RefreshCw } from "lucide-react";
export function Loading({ label }: { label: string }) {
  return (
    <div className="state" role="status">
      <LoaderCircle className="spin" size={24} />
      <p>{label}</p>
    </div>
  );
}
export function Empty({
  title,
  body,
  action,
}: {
  title: string;
  body?: string;
  action?: React.ReactNode;
}) {
  return (
    <div className="state empty">
      <span className="empty-icon">
        <BookOpen size={27} />
      </span>
      <h3>{title}</h3>
      {body && <p>{body}</p>}
      {action}
    </div>
  );
}
export function Failure({
  label,
  retry,
}: {
  label: string;
  retry: () => void;
}) {
  return (
    <div className="state" role="alert">
      <p>{label}</p>
      <button className="button secondary" onClick={retry}>
        <RefreshCw size={16} />
        Retry / 重试
      </button>
    </div>
  );
}
