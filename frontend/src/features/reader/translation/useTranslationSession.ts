import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError } from "../../../shared/api";
import type { ReaderTarget } from "../types";
import {
  cancelTranslationJob, loadTranslation, loadTranslationJob, submitTranslation, translationRequestId,
  type TranslationJob, type TranslationLanguage, type TranslationOverview, type TranslationRequest,
} from "./api";

export function isActiveTranslation(job: TranslationJob | null) {
  return job?.status === "queued" || job?.status === "running";
}

function newestJob(current: TranslationJob | null, incoming: TranslationJob) {
  if (!current) return incoming;
  if (current.id !== incoming.id) return current.created_at > incoming.created_at ? current : incoming;
  if (!isActiveTranslation(current) && isActiveTranslation(incoming)) return current;
  return current.updated_at > incoming.updated_at ? current : incoming;
}

type TranslationAction = Pick<TranslationRequest, "mode" | "page" | "quote">;

/** The calling component is keyed by owner, document version, target language and selection. */
export function useTranslationSession({ target, owner, version, language, page, selection = false, enabled = true, accountRevision = 0, onChanged }: {
  target: ReaderTarget;
  owner: number;
  version: string;
  language: TranslationLanguage;
  page: number;
  selection?: boolean;
  enabled?: boolean;
  accountRevision?: number;
  onChanged?: () => void;
}) {
  const { kind, id } = target;
  const [overview, setOverview] = useState<TranslationOverview | null>(null);
  const [job, setJob] = useState<TranslationJob | null>(null);
  const [loading, setLoading] = useState(true);
  const [busy, setBusy] = useState(false);
  const [loadError, setLoadError] = useState<unknown>(null);
  const [actionError, setActionError] = useState<unknown>(null);
  const [pollError, setPollError] = useState<unknown>(null);
  const [revision, setRevision] = useState(0);
  const mutation = useRef<AbortController | null>(null);
  const lastRequest = useRef<{ key: string; id: string } | null>(null);
  const mutationRevision = useRef(0);

  const refresh = useCallback(() => setRevision((value) => value + 1), []);
  const changed = onChanged ?? refresh;
  const activeId = isActiveTranslation(job) ? job!.id : null;

  useEffect(() => {
    if (!enabled) return;
    const controller = new AbortController();
    const atMutation = mutationRevision.current;
    setLoading(true);
    setLoadError(null);
    void loadTranslation({ kind, id }, owner, version, language, page, controller.signal).then((value) => {
      if (controller.signal.aborted) return;
      setOverview(value);
      if (!selection && value.job && atMutation === mutationRevision.current) {
        setJob((current) => newestJob(current, value.job!));
      }
    }).catch((failure) => {
      if (!controller.signal.aborted) setLoadError(failure);
    }).finally(() => {
      if (!controller.signal.aborted) setLoading(false);
    });
    return () => controller.abort();
  }, [kind, id, owner, version, language, page, selection, enabled, revision, accountRevision]);

  useEffect(() => {
    if (!enabled || !activeId) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;

    async function poll() {
      try {
        const value = await loadTranslationJob(activeId!, owner, controller.signal);
        if (controller.signal.aborted) return;
        setPollError(null);
        setJob((current) => newestJob(current, value));
        if (isActiveTranslation(value)) timer = setTimeout(poll, 1800);
        else changed();
      } catch (failure) {
        if (controller.signal.aborted) return;
        setPollError(failure);
        if (!(failure instanceof ApiError) || ![401, 403, 404, 409].includes(failure.status)) {
          timer = setTimeout(poll, 4000);
        }
      }
    }
    timer = setTimeout(poll, 1000);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [activeId, owner, changed, enabled, revision]);

  useEffect(() => () => mutation.current?.abort(), []);

  async function submit(action: TranslationAction) {
    if (mutation.current || activeId) return;
    const controller = new AbortController();
    const key = JSON.stringify(action);
    const requestId = lastRequest.current?.key === key ? lastRequest.current.id : translationRequestId();
    lastRequest.current = { key, id: requestId };
    mutation.current = controller;
    mutationRevision.current += 1;
    setBusy(true);
    setActionError(null);
    setPollError(null);
    try {
      const value = await submitTranslation({ kind, id }, owner, {
        ...action, version, language, request_id: requestId,
      }, controller.signal);
      if (controller.signal.aborted) return;
      lastRequest.current = null;
      setJob(value);
    } catch (failure) {
      if (!controller.signal.aborted) setActionError(failure);
    } finally {
      mutation.current = null;
      if (!controller.signal.aborted) {
        setBusy(false);
        changed();
      }
    }
  }

  async function cancel() {
    if (!job?.can_cancel || mutation.current) return;
    const controller = new AbortController();
    mutation.current = controller;
    mutationRevision.current += 1;
    setBusy(true);
    setActionError(null);
    try {
      const value = await cancelTranslationJob(job.id, owner, controller.signal);
      if (!controller.signal.aborted) setJob((current) => newestJob(current, value));
    } catch (failure) {
      if (!controller.signal.aborted) setActionError(failure);
    } finally {
      mutation.current = null;
      if (!controller.signal.aborted) {
        setBusy(false);
        changed();
      }
    }
  }

  return { overview, job, busy, loading, loadError, actionError, pollError, active: !!activeId, refresh, submit, cancel };
}
