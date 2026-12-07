import type { Paper } from "./types";
import { usePreferences } from "../features/settings/preferences";
import "./PublicationInfo.css";

/** Acquisition platforms and publication evidence carry separate meanings. */
export function PublicationInfo({
  paper,
  details = false,
}: {
  paper: Paper;
  details?: boolean;
}) {
  const { locale, tr } = usePreferences();
  const publication = paper.publication;
  const status = publication?.status || "unknown";
  const venue = publication?.venue;
  // 已核对或待核对的记录以核验结果为准，不能回退展示已发现不一致的作者DOI。
  const doi =
    status === "verified" || status === "review_required"
      ? publication?.doi
      : publication?.doi || paper.doi;
  const sourceUrl = publication?.source_url;
  const publicationYear = publication?.year;
  const acquisitionSources = paper.acquisition_sources || [];
  const venueLabel = (name: string, kind?: "conference" | "journal" | null) =>
    kind === "conference"
      ? tr(`会议：${name}`, `Conference: ${name}`)
      : kind === "journal"
        ? tr(`期刊：${name}`, `Journal: ${name}`)
        : tr(`发表信息：${name}`, `Publication: ${name}`);
  const warning =
    locale === "zh"
      ? publication?.warning
          ?.replaceAll(
            "Publication metadata lookup failed; retry later.",
            "部分辅助书目来源暂不可用，将按计划重试；已取得的依据保留。",
          )
          .replaceAll(
            "The reported DOI differs from the matched publication record.",
            "采集记录中的DOI与当前匹配的发表记录不一致。",
          )
          .replaceAll(
            "The latest lookup did not reconfirm this saved match; previous evidence is retained.",
            "本次未能重新确认该关联，暂保留此前的核验依据。",
          )
      : publication?.warning;
  const evidence = (publication?.evidence || []).filter((item) =>
    /^https:\/\//i.test(item.url),
  );
  const lookupOutcome = (outcome: string, status: string) => {
    const labels: Record<string, [string, string]> = {
      matched: [
        "查询成功，取得候选记录",
        "Query succeeded with candidate records",
      ],
      no_match: ["查询成功，未找到匹配", "Query succeeded without a match"],
      error: ["来源查询失败", "Provider query failed"],
      failed: ["来源查询失败", "Provider query failed"],
      cooldown: ["来源冷却，暂缓查询", "Provider cooldown; query deferred"],
      blocked: ["来源暂停，暂缓查询", "Provider paused; query deferred"],
      skipped: ["本次暂缓查询", "Query deferred this time"],
    };
    const label = labels[outcome] || labels[status];
    return label
      ? tr(...label)
      : tr("尚未确认查询结果", "Query outcome not confirmed");
  };
  const lookupIssue = (code: string) => {
    const labels: Record<string, [string, string]> = {
      challenge: ["来源要求访问验证", "Provider requires access verification"],
      access_denied: ["来源拒绝访问", "Provider denied access"],
      rate_limited: ["来源限流", "Provider rate limit"],
      timeout: ["来源请求超时", "Provider request timed out"],
      network_error: ["无法连接来源", "Provider connection failed"],
      server_error: ["来源服务暂不可用", "Provider service unavailable"],
      invalid_response: [
        "来源响应未通过校验",
        "Provider response validation failed",
      ],
      provider_http_error: ["来源拒绝本次查询", "Provider rejected this query"],
    };
    return labels[code]
      ? tr(...labels[code])
      : tr("来源查询暂未完成", "Provider query did not finish");
  };
  const label =
    status === "review_required"
      ? tr("发表候选待核对", "Publication candidate needs review")
      : venue &&
          [
            "author_reported",
            "source_record",
            "verified",
            "editorial_label",
          ].includes(status)
        ? venueLabel(venue, publication?.kind)
        : tr("发表信息待核验", "Publication not verified");
  const explanation =
    status === "verified"
      ? tr(
          "已根据标识或题名与作者核对，关联到书目来源中的发表记录。发表年份与预印本首投年份分别记录。",
          "A publication record was linked after checking identifiers or the title and authors. Its publication year is separate from the preprint submission year.",
        )
      : status === "review_required"
        ? tr(
            "找到的发表候选存在歧义或字段冲突，尚未确认关联；请核对下方来源。",
            "Publication candidates are ambiguous or have conflicting fields. The link is not confirmed; review the sources below.",
          )
        : status === "author_reported"
          ? tr(
              "发表备注由作者填写，尚未独立核验。",
              "Publication details were provided by the author and have not been independently verified.",
            )
          : status === "source_record"
            ? tr(
                "会议或期刊信息来自当前取得的来源记录。",
                "The venue or journal is reported by the acquired source record.",
              )
            : status === "editorial_label"
              ? tr(
                  "这是人工整理样例中的发表标注，尚未独立核验。",
                  "This publication is an editorial label in a curated example and has not been independently verified.",
                )
              : publication?.lookup_outcome === "no_match"
                ? tr(
                    "已完成书目查询，尚未取得足够依据自动关联会议或期刊记录。未自动关联不能据此判断是否中稿。",
                    "Bibliographic queries completed without enough evidence for an automatic conference or journal link. This does not establish acceptance or rejection.",
                  )
                : publication?.lookup_outcome === "incomplete"
                  ? tr(
                      "书目查询因来源失败或冷却等待而未完成，已取得的线索保留，来源恢复后可重试。",
                      "Bibliographic queries are incomplete because of provider failures or cooldowns. Existing evidence is retained and queries can retry when providers recover.",
                    )
                  : tr(
                      "当前未取得可核验的会议或期刊信息。arXiv 标识说明采集来源，不能据此判断是否中稿。",
                      "A verifiable conference or journal record is not available. An arXiv source label does not establish acceptance or rejection.",
                    );

  if (!details) {
    return (
      <p
        className={`publication-info publication-${status}`}
        title={explanation}
      >
        {label}
        {publicationYear &&
        !venue?.includes(String(publicationYear)) &&
        status !== "review_required" &&
        status !== "unknown"
          ? ` · ${publicationYear}`
          : ""}
      </p>
    );
  }

  return (
    <section
      className="publication-details"
      aria-label={tr("书目与发表信息", "Bibliography and publication")}
    >
      <h2>{tr("书目与发表信息", "Bibliography and publication")}</h2>
      <dl>
        <div>
          <dt>
            {acquisitionSources.length > 1
              ? tr("主要采集来源", "Primary acquisition source")
              : tr("采集来源", "Acquisition source")}
          </dt>
          <dd>{paper.source}</dd>
        </div>
        {acquisitionSources.length > 1 && (
          <div>
            <dt>{tr("全部采集来源", "All acquisition sources")}</dt>
            <dd>
              <ul className="publication-acquisitions">
                {acquisitionSources.map((source, index) => (
                  <li key={`${source.source_id}-${source.native_id}-${index}`}>
                    {/^https:\/\//i.test(source.url) ? (
                      <a href={source.url} target="_blank" rel="noreferrer">
                        {source.name || source.source_id}
                      </a>
                    ) : (
                      <span>{source.name || source.source_id}</span>
                    )}
                    {source.native_id && (
                      <span
                        className="publication-native-id"
                        title={tr("来源内标识", "Identifier within the source")}
                      >
                        {source.native_id}
                      </span>
                    )}
                  </li>
                ))}
              </ul>
              <p className="publication-acquisitions-note">
                {tr(
                  "这些来源记录对应同一篇论文，在论文总数中只计一篇。",
                  "These source records belong to one paper, counted once in the catalog.",
                )}
              </p>
            </dd>
          </div>
        )}
        <div>
          <dt>{tr("发表信息", "Publication")}</dt>
          <dd>{label}</dd>
        </div>
        {publicationYear &&
          status !== "review_required" &&
          status !== "unknown" && (
            <div>
              <dt>{tr("发表年份", "Publication year")}</dt>
              <dd>{publicationYear}</dd>
            </div>
          )}
        {doi && (
          <div>
            <dt>DOI</dt>
            <dd>
              <a
                href={`https://doi.org/${encodeURIComponent(doi)}`}
                target="_blank"
                rel="noreferrer"
              >
                {doi}
              </a>
            </dd>
          </div>
        )}
      </dl>
      <p>{explanation}</p>
      {warning && <p>{warning}</p>}
      {publication?.checked_at && (
        <p>
          {tr("最近检查", "Last checked")}:{" "}
          {new Date(publication.checked_at).toLocaleString(
            locale === "zh" ? "zh-CN" : "en-GB",
          )}
        </p>
      )}
      {!!publication?.provider_outcomes?.length && (
        <section
          className="publication-lookups"
          aria-label={tr("最近书目查询", "Latest bibliographic queries")}
        >
          <h3>{tr("最近书目查询", "Latest bibliographic queries")}</h3>
          <p>
            {tr(
              "无匹配是一次成功查询的结果；失败或冷却表示查询未完成，都不能据此判断论文是否中稿。",
              "No match is the result of a successful query. A failure or cooldown means the query did not finish. Neither establishes acceptance or rejection.",
            )}
          </p>
          <ul>
            {publication.provider_outcomes.map((item, index) => (
              <li key={`${item.provider}-${index}`}>
                <strong>{item.provider}</strong>
                {": "}
                {lookupOutcome(item.outcome, item.status)}
                {item.error_code && (
                  <span> · {lookupIssue(item.error_code)}</span>
                )}
                {item.retry_at && (
                  <span>
                    {" · "}
                    {tr("可重试时间", "Retry from")}
                    {": "}
                    {new Date(item.retry_at).toLocaleString(
                      locale === "zh" ? "zh-CN" : "en-GB",
                    )}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      {evidence.length > 0 && (
        <ul
          className="publication-evidence"
          aria-label={tr("发表信息依据", "Publication evidence")}
        >
          {evidence.map((item, index) => (
            <li key={`${item.url}-${index}`}>
              <a href={item.url} target="_blank" rel="noreferrer">
                {item.provider || tr("书目来源", "Bibliographic source")}
              </a>
              {item.method && (
                <span>
                  {" "}
                  ·{" "}
                  {item.method === "doi" || item.method === "exact_doi"
                    ? tr("DOI核对", "DOI check")
                    : item.method === "title_author" ||
                        item.method === "exact_title_author" ||
                        item.method === "exact_title_authors"
                      ? tr("题名与作者核对", "Title and author check")
                      : item.method === "arxiv_id" ||
                          item.method === "arxiv_link" ||
                          item.method === "explicit_arxiv_link"
                        ? tr("arXiv标识关联", "arXiv identifier link")
                        : tr("书目记录核对", "Bibliographic record check")}
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
      {!!publication?.candidates?.length && (
        <section
          aria-label={tr("待核对发表候选", "Publication candidates for review")}
        >
          <h3>{tr("待核对发表候选", "Publication candidates for review")}</h3>
          <ul className="publication-evidence">
            {publication.candidates.map((candidate, index) => (
              <li key={`${candidate.source_url}-${index}`}>
                {/^https:\/\//i.test(candidate.source_url) ? (
                  <a
                    href={candidate.source_url}
                    target="_blank"
                    rel="noreferrer"
                  >
                    {candidate.title}
                  </a>
                ) : (
                  candidate.title
                )}
                <span>
                  {" "}
                  · {venueLabel(candidate.venue, candidate.kind)}
                  {candidate.year ? ` · ${candidate.year}` : ""} ·{" "}
                  {candidate.provider}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {sourceUrl &&
        /^https:\/\//i.test(sourceUrl) &&
        !evidence.some((item) => item.url === sourceUrl) && (
          <a
            className="text-link"
            href={sourceUrl}
            target="_blank"
            rel="noreferrer"
          >
            {tr("查看信息来源", "View the source record")}
          </a>
        )}
    </section>
  );
}
