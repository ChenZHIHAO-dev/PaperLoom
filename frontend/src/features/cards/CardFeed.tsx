import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Bookmark,
  ChevronRight,
  FilePenLine,
  Layers,
  Search,
  UserPlus,
  BookOpen,
  Files,
} from "lucide-react";
import { useAuth } from "../auth/AuthProvider";
import { usePreferences } from "../settings/preferences";
import { api } from "../../shared/api";
import { DiscoverPage } from "../discover/DiscoverPage";
import { SearchPage } from "../search/SearchPage";
import type { Paper } from "../../shared/types";
import {
  getCard,
  type Card,
  type Candidate,
  type CardPage,
  tagSettings,
} from "./api";
import { loadPaper } from "../paper/api";
import { CardEditor } from "./CardEditor";
import { CardReader, PaperCover } from "./CardReader";
import "./cards.css";

type Mode = "published" | "draft" | "archived" | "candidate" | "catalog";
type Props = {
  search?: string;
  revision: number;
  openPaper: (p: Paper) => void;
  toggleSaved: (p: Pick<Paper, "id" | "saved">) => Promise<boolean | null>;
  configure: () => void;
  onHome: () => void;
  onEdit: (item?: Card | Candidate) => void;
  initialMode?: Card["status"];
};

export function CardFeed({
  search,
  revision,
  openPaper,
  toggleSaved,
  configure,
  onHome,
  onEdit,
  initialMode = "published",
}: Props) {
  const { user, openLogin, openRegistration } = useAuth();
  const { tr } = usePreferences();
  const [mode, setMode] = useState<Mode>(initialMode);
  const [tag, setTag] = useState("");
  const [tabs, setTabs] = useState<string[]>([]);
  const [lookup, setLookup] = useState("");
  const [filter, setFilter] = useState("");
  const [offset, setOffset] = useState(0);
  const [page, setPage] = useState<CardPage<Card | Candidate>>({
    items: [],
    total: 0,
  });
  const [busy, setBusy] = useState(true);
  const [failed, setFailed] = useState(false);
  const [reload, setReload] = useState(0);
  const [index, setIndex] = useState<number | null>(null);
  const [available, setAvailable] = useState<string[]>([]);
  const closeReader = useCallback(() => setIndex(null), []);
  const published = mode === "published";
  const catalog = mode === "catalog";
  const scope = published
    ? "published"
    : mode === "candidate"
      ? "candidate"
      : "mine";
  const q = (search ?? filter).slice(0, 200);
  const params = new URLSearchParams({
    scope,
    q,
    tag: published ? tag : "",
    limit: "24",
    offset: String(offset),
  });
  if (scope === "mine") params.set("status", mode);
  const path = "/cards?" + params;
  const pendingNext = useRef(false);

  useEffect(() => {
    let live = true;
    tagSettings()
      .then((r) => {
        if (live) setTabs(r.tags);
      })
      .catch(() => {});
    return () => {
      live = false;
    };
  }, [user]);
  useEffect(() => {
    if (catalog) return;
    const controller = new AbortController();
    setBusy(true);
    setFailed(false);
    api<CardPage<Card | Candidate>>(path, { signal: controller.signal })
      .then((r) => {
        if (controller.signal.aborted) return;
        if (published && !tag)
          setAvailable((prev) => [
            ...new Set([
              ...(offset ? prev : []),
              ...r.items.flatMap((c) => c.tags),
            ]),
          ]);
        setPage((old) => ({
          items: [...old.items.slice(0, offset), ...r.items],
          total: r.total,
        }));
        const advance = pendingNext.current;
        setIndex((i) =>
          i === null || !r.total
            ? null
            : Math.min(i + Number(advance), r.total - 1),
        );
      })
      .catch(() => {
        if (!controller.signal.aborted) {
          setFailed(true);
          setIndex(null);
        }
      })
      .finally(() => {
        if (!controller.signal.aborted) {
          pendingNext.current = false;
          setBusy(false);
        }
      });
    return () => controller.abort();
  }, [catalog, path, reload, revision, offset, published, tag]);
  function reset() {
    pendingNext.current = false;
    setOffset(0);
    setIndex(null);
    setPage({ items: [], total: 0 });
    setFailed(false);
    setBusy(true);
  }
  function change(next: Mode) {
    if (next === mode && !tag && !filter) return;
    reset();
    setMode(next);
    setTag("");
    setLookup("");
    setFilter("");
  }
  function edit(item?: Card | Candidate) {
    if (!user) return openLogin();
    setIndex(null);
    onEdit(item);
  }
  const active = index === null ? null : page.items[index];
  const openPrevious = index !== null && index > 0;
  const openNext = index !== null && index + 1 < page.total;
  const more = page.items.length < page.total;
  function step(delta: -1 | 1) {
    if (index === null || busy) return;
    if (delta === 1 && openNext && index + 1 >= page.items.length) {
      pendingNext.current = true;
      setOffset((n) => n + 24);
    } else if (delta === 1 ? openNext : openPrevious) setIndex(index + delta);
  }
  async function saveBookmark(card: Card) {
    const saved = await toggleSaved({ id: card.paper_id, saved: card.saved });
    if (saved !== null)
      setPage((old) => ({
        ...old,
        items: old.items.map((c) =>
          c.paper_id === card.paper_id ? { ...c, saved } : c,
        ),
      }));
    return saved;
  }
  const filters = [...new Set([...tabs, ...available, tag].filter(Boolean))];
  return (
    <section className="pl-cards">
      <header className="pl-cards-heading">
        {search !== undefined ? (
          <>
            <button
              className="icon-button"
              aria-label={tr("返回发现", "Discover")}
              onClick={onHome}
            >
              <ArrowLeft size={20} />
            </button>
            <h1>{tr("搜索结果", "Search results")}</h1>
            <button
              className="button secondary"
              onClick={() => change(catalog ? "published" : "catalog")}
            >
              {catalog
                ? tr("搜索卡片", "Search cards")
                : tr("搜索全部论文", "Search all papers")}
            </button>
          </>
        ) : (
          <>
            <h1>{tr("发现", "Discover")}</h1>
            {user && (
              <span className="auth-identity" title={user.username}>
                @{user.username}
              </span>
            )}
            <button
              className="button secondary"
              onClick={() => change(catalog ? "published" : "catalog")}
            >
              <BookOpen size={17} />
              {catalog ? tr("返回精选", "Featured") : tr("全部论文", "Catalog")}
            </button>
            {!user &&
              (openRegistration ? (
                <button className="button primary" onClick={openRegistration}>
                  <UserPlus size={17} />
                  {tr("注册", "Create account")}
                </button>
              ) : (
                <button className="button primary" onClick={openLogin}>
                  {tr("登录创作", "Sign in to publish")}
                </button>
              ))}
          </>
        )}
      </header>
      {catalog ? (
        search !== undefined ? (
          <SearchPage
            query={search}
            openPaper={openPaper}
            toggleSaved={toggleSaved}
            revision={revision}
          />
        ) : (
          <DiscoverPage
            openPaper={openPaper}
            toggleSaved={toggleSaved}
            revision={revision}
          />
        )
      ) : (
        <>
          {user && search === undefined && (
            <nav
              className="pl-sections"
              aria-label={tr("卡片管理", "Card management")}
            >
              {(
                [
                  ["published", tr("精选", "Featured")],
                  ["candidate", tr("候选池", "Candidates")],
                  ["draft", tr("我的草稿", "My drafts")],
                  ["archived", tr("已归档", "Archived")],
                ] as const
              ).map(([key, label]) => (
                <button
                  key={key}
                  aria-pressed={mode === key}
                  onClick={() => change(key)}
                >
                  {label}
                </button>
              ))}
            </nav>
          )}
          {published && filters.length > 0 && (
            <div className="pl-filter-strip">
              {["", ...filters].map((t) => (
                <button
                  key={t}
                  aria-pressed={tag === t}
                  onClick={() => {
                    if (tag !== t) {
                      reset();
                      setTag(t);
                    }
                  }}
                >
                  {t || tr("全部", "All")}
                </button>
              ))}
            </div>
          )}
          {!published && (
            <form
              className="pl-lookup"
              onSubmit={(e) => {
                e.preventDefault();
                if (lookup.trim() !== filter) {
                  reset();
                  setFilter(lookup.trim());
                }
              }}
            >
              <Search size={17} />
              <input
                value={lookup}
                maxLength={200}
                placeholder={tr(
                  "搜索标题、会议或标签",
                  "Search titles, venues or tags",
                )}
                onChange={(e) => setLookup(e.target.value)}
                aria-label={tr("筛选列表", "Filter list")}
              />
              <button type="submit">{tr("搜索", "Search")}</button>
            </form>
          )}
          {failed ? (
            <p role="alert">
              {tr("卡片读取失败。", "Could not load cards.")}{" "}
              <button
                className="button secondary"
                onClick={() => setReload((n) => n + 1)}
              >
                {tr("重试", "Retry")}
              </button>
            </p>
          ) : !page.items.length ? (
            busy ? (
              <p role="status">{tr("正在读取…", "Loading…")}</p>
            ) : (
              <div className="pl-blank">
                <span>
                  <Files size={34} strokeWidth={1.5} />
                </span>
                <h2>
                  {tag || q
                    ? tr("没有匹配的论文", "No matching papers")
                    : published
                      ? tr("还没有发布的卡片", "No published cards yet")
                      : tr("这里还没有论文", "No papers here yet")}
                </h2>
                {published && !q && !tag ? (
                  <>
                    <p>
                      {tr(
                        "从 Markdown 笔记或一篇候选论文开始，配上方法图和实验结果。",
                        "Start with Markdown notes or a paper, then add figures and results.",
                      )}
                    </p>
                    <div>
                      <button className="button primary" onClick={() => edit()}>
                        <FilePenLine size={16} />
                        {user
                          ? tr("创建第一张卡片", "Create a card")
                          : tr("登录后发布", "Sign in to publish")}
                      </button>
                      {user && (
                        <button
                          className="button secondary"
                          onClick={() => change("candidate")}
                        >
                          {tr("从候选池选择", "Choose a candidate")}
                        </button>
                      )}
                    </div>
                  </>
                ) : (
                  <button
                    className="button secondary"
                    onClick={() =>
                      search !== undefined
                        ? change("catalog")
                        : change("published")
                    }
                  >
                    {search !== undefined
                      ? tr("搜索全部论文", "Search all papers")
                      : tr("查看全部精选", "Browse featured")}
                  </button>
                )}
              </div>
            )
          ) : published ? (
            <div className="pl-wall">
              {page.items.map(
                (card, i) =>
                  card.status !== "candidate" && (
                    <Tile
                      key={card.id}
                      card={card}
                      open={() => setIndex(i)}
                      bookmark={() => void saveBookmark(card)}
                    />
                  ),
              )}
            </div>
          ) : (
            <div className="pl-worklist">
              {page.items.map((card) => (
                <article key={card.id}>
                  <div>
                    <h3>{card.title_zh || card.title_en}</h3>
                    {card.title_zh && card.title_en && <p>{card.title_en}</p>}
                    {(card.venue || card.year || card.tags.length > 0) && (
                      <small>
                        {[card.venue, card.year, ...card.tags]
                          .filter(Boolean)
                          .join(" · ")}
                      </small>
                    )}
                  </div>
                  <button
                    className="button secondary"
                    onClick={() => edit(card)}
                  >
                    {card.status === "candidate"
                      ? tr("制卡", "Create card")
                      : tr("编辑", "Edit")}
                    <ChevronRight size={14} />
                  </button>
                </article>
              ))}
            </div>
          )}
          {!failed && more && (
            <button
              className="button secondary pl-more"
              disabled={busy}
              onClick={() => setOffset((n) => n + 24)}
            >
              {tr("加载更多", "Load more")} · {page.items.length} / {page.total}
            </button>
          )}
          {active && active.status === "published" && (
            <CardReader
              key={active.id}
              card={active}
              onClose={closeReader}
              previous={openPrevious ? () => step(-1) : undefined}
              next={openNext ? () => step(1) : undefined}
              configure={configure}
              onEdit={() => edit(active)}
              onBookmark={() => saveBookmark(active)}
            />
          )}
        </>
      )}
    </section>
  );
}

function Tile({
  card,
  open,
  bookmark,
}: {
  card: Card;
  open: () => void;
  bookmark: () => void;
}) {
  const { tr } = usePreferences();
  const box = useRef<HTMLElement>(null);
  useEffect(() => {
    const node = box.current!;
    const obs = new ResizeObserver(() => {
      node.style.gridRowEnd =
        "span " +
        Math.ceil(
          (node.firstElementChild!.getBoundingClientRect().height + 24) / 4,
        );
    });
    obs.observe(node.firstElementChild!);
    return () => obs.disconnect();
  }, []);
  return (
    <article ref={box} className="pl-tile">
      <div>
        <button
          className="pl-tile-open"
          onClick={open}
          aria-label={card.title_zh || card.title_en}
        >
          <PaperCover card={card} />
          {card.images.length > 1 && (
            <span className="pl-stack">
              <Layers size={14} />
              {card.images.length}
            </span>
          )}
          {card.images.length > 0 && (
            <strong>{card.title_zh || card.title_en}</strong>
          )}
        </button>
        <div className="pl-tile-foot">
          <span>{[card.venue, card.year].filter(Boolean).join(" · ")}</span>
          <button
            className="icon-button"
            onClick={bookmark}
            aria-pressed={card.saved}
            aria-label={
              card.saved ? tr("取消收藏", "Unsave") : tr("收藏", "Save")
            }
          >
            <Bookmark size={18} fill={card.saved ? "currentColor" : "none"} />
          </button>
        </div>
        {card.tags.length > 0 && (
          <div className="pl-tags">
            {card.tags.map((t) => (
              <span key={t}>#{t}</span>
            ))}
          </div>
        )}
      </div>
    </article>
  );
}

// Reload from the current session's API, never from a private draft in history.state.
export function ComposerPage({
  target,
  onClose,
  onSaved,
}: {
  target: string;
  onClose: () => void;
  onSaved: (card: Card) => void;
}) {
  const { tr } = usePreferences();
  const [initial, setInitial] = useState<Partial<Card> | null>(
    target === "new" ? {} : null,
  );
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (target === "new") return;
    const controller = new AbortController();
    async function read(): Promise<Partial<Card>> {
      if (target.startsWith("source:")) {
        const paper = await loadPaper(target.slice(7));
        return {
          paper_id: paper.id,
          title_en: paper.title,
          title_zh: paper.title_zh,
          venue: paper.venue,
          year: paper.year,
          url: paper.url,
          tags: paper.tags.slice(0, 5),
          status: "draft",
        };
      }
      if (!/^card-[0-9a-f]{32}$/.test(target)) throw Error();
      const card = await getCard(target, controller.signal);
      if (!card.can_edit) throw Error();
      return card;
    }
    read()
      .then((card) => {
        if (!controller.signal.aborted) setInitial(card);
      })
      .catch(() => {
        if (!controller.signal.aborted) setFailed(true);
      });
    return () => controller.abort();
  }, [target]);

  if (!initial)
    return (
      <div className="reader-loading-route">
        <div className="pl-blank">
          <p role="status">
            {failed
              ? tr(
                  "卡片不存在或没有编辑权限。",
                  "This card is unavailable for editing.",
                )
              : tr("正在打开编辑器…", "Opening editor…")}
          </p>
          <button className="button secondary" onClick={onClose}>
            {tr("返回", "Back")}
          </button>
        </div>
      </div>
    );
  return <CardEditor initial={initial} onClose={onClose} onSaved={onSaved} />;
}
