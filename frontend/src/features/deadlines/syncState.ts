export type SyncNotice =
  "queued" | "running" | "cooldown" | "failed" | "forbidden";
export function syncNoticeForStatus(status: number): SyncNotice {
  if (status === 202) return "queued";
  if (status === 409) return "running";
  if (status === 429) return "cooldown";
  return status === 401 || status === 403 ? "forbidden" : "failed";
}
export function syncFinished(
  status: string | undefined,
  attempt: string | null | undefined,
  previousAttempt: string | null | undefined,
  observedRunning: boolean,
) {
  return (
    status !== "running" && (observedRunning || attempt !== previousAttempt)
  );
}
