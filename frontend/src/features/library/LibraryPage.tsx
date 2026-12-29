import { useCallback, useEffect, useRef, useState, type ChangeEvent, type FormEvent, type ReactNode } from "react";
import {
  BookOpen, ChevronLeft, ChevronRight, Cloud, Download, FileText,
  NotebookPen, Search, Trash2, Upload,
} from "lucide-react";
import type { Paper } from "../../shared/types";
import { Empty, Loading, Failure } from "../../shared/State";
import { usePreferences } from "../settings/preferences";
import { useAuth } from "../auth/AuthProvider";
import {
  loadLibrary, uploadLocalPaper, type LibraryCollection, type LibraryQuery, type LocalPaper,
} from "./api";
import { fileSize, libraryError } from "./copy";
import { LocalPaperDialog } from "./LocalPaperDialog";
import { folderPaths, FolderEditor, FolderTools, MoveButton, useFolderEditor } from "./Folders";
import { ApiError } from "../../shared/api";

interface LibraryProps {
  openPaper: (paper: Paper) => void;
  openLocalReader: (id: string) => void;
  toggleSaved: (paper: Paper) => Promise<boolean | null>;
  revision: number;
}

const PAGE_SIZE = 24;
const INITIAL_QUERY: LibraryQuery = { source: "all", filter: "all", q: "", offset: 0, limit: PAGE_SIZE };
const MAX_UPLOAD_BYTES = 20 * 1024 * 1024;

export function LibraryPage(props: LibraryProps) {
  const { tr } = usePreferences();
  const { user, openLogin } = useAuth();
  if (user) return <AccountLibrary key={user.id} owner={Number(user.id)} {...props} />;

  return (
    <>
      <header className="page-heading"><h1>{tr("我的论文库", "My library")}</h1></header>
      <Empty
        title={tr("登录后管理论文库", "Sign in to manage your library")}
        body={tr("登录后可导入本地 PDF、收藏云端论文和保存阅读笔记。", "Sign in to import PDFs, save cloud papers, and keep reading notes.")}
        action={<button className="button primary" type="button" onClick={openLogin}>{tr("登录", "Sign in")}</button>}
      />
    </>
  );
}

function AccountLibrary({ openPaper, openLocalReader, toggleSaved, revision, owner }: LibraryProps & { owner: number }) {
  const { locale, tr } = usePreferences();
  const [query, setQuery] = useState(INITIAL_QUERY);
  const [search, setSearch] = useState("");
  const [collection, setCollection] = useState<LibraryCollection | null>(null);
  const { editor, edit, close } = useFolderEditor();
  const [folders, setFolders] = useState<ReturnType<typeof folderPaths>>([]);
  const paths = new Map(folders.map((folder) => [folder.id, folder.path]));
  const [failed, setFailed] = useState(false);
  const [requestVersion, setRequestVersion] = useState(0);
  const [activePaper, setActivePaper] = useState<LocalPaper | null>(null);
  const [uploading, setUploading] = useState(false);
  const [notice, setNotice] = useState<{ message: string; error?: boolean } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const activeUpload = useRef<AbortController | null>(null);
  const closeDetails = useCallback(() => setActivePaper(null), []);

  useEffect(() => {
    const controller = new AbortController();
    setCollection(null);
    setFailed(false);
    void loadLibrary(query, controller.signal, owner).then((result) => {
      if (controller.signal.aborted) return;
      setFolders(folderPaths(result.folders ?? []));
      if (!result.items.length && query.offset > 0) {
        setQuery((current) => ({ ...current, offset: Math.max(0, current.offset - PAGE_SIZE) }));
      } else {
        setCollection(result);
      }
    }).catch((error) => {
      if (controller.signal.aborted) return;
      if (query.folder && error instanceof ApiError && error.code === "folder_not_found") {
        setQuery((current) => ({ ...current, folder: undefined, offset: 0 }));
      } else setFailed(true);
    });
    return () => controller.abort();
  }, [query, revision, requestVersion, owner]);
  useEffect(() => () => activeUpload.current?.abort(), []);

  function updateQuery(partial: Partial<LibraryQuery>) {
    setQuery((current) => ({ ...current, offset: 0, ...partial }));
  }

  function submitSearch(event: FormEvent) {
    event.preventDefault();
    updateQuery({ q: search.trim() });
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    event.target.value = "";
    if (!file || activeUpload.current) return;
    if (!file.name.toLowerCase().endsWith(".pdf")) {
      setNotice({ message: tr("请选择 PDF 文件。", "Choose a PDF file."), error: true });
      return;
    }
    if (file.size > MAX_UPLOAD_BYTES) {
      setNotice({ message: tr("单份 PDF 不能超过 20 MiB。", "Each PDF must be 20 MiB or smaller."), error: true });
      return;
    }
    const controller = new AbortController();
    activeUpload.current = controller;
    setUploading(true);
    setNotice(null);
    try {
      const result = await uploadLocalPaper(file, controller.signal, owner);
      if (controller.signal.aborted) return;
      setNotice({
        message: result.duplicate
          ? tr("这份 PDF 已在论文库中。", "This PDF is already in your library.")
          : tr("PDF 已加入论文库。", "PDF added to your library."),
      });
      setSearch("");
      updateQuery({ source: "all", filter: "all", q: "", folder: undefined });
      if (result.duplicate) setActivePaper(result.item);
    } catch (error) {
      if (!controller.signal.aborted) setNotice({ message: libraryError(error, tr), error: true });
    } finally {
      if (activeUpload.current === controller) activeUpload.current = null;
      if (!controller.signal.aborted) setUploading(false);
    }
  }

  function localChanged(change: "saved" | "deleted") {
    closeDetails();
    setRequestVersion((version) => version + 1);
    setNotice({
      message: change === "saved"
        ? tr("论文信息已保存。", "Paper details saved.")
        : tr("本地论文已删除。", "Local paper deleted."),
    });
  }

  const sources = [
    { value: "all", label: tr("全部论文", "All papers"), icon: BookOpen },
    { value: "local", label: tr("本地上传", "Local uploads"), icon: FileText },
    { value: "cloud", label: tr("云端论文", "Cloud papers"), icon: Cloud },
  ] as const;
  const canExport = (collection?.counts.cloud ?? 0) > 0;
  const isFiltered = !!query.q || query.filter === "notes" || !!query.folder;

  return (
    <div className="personal-library">
      <header className="page-heading library-page-heading">
        <div>
          <h1>{tr("我的论文库", "My library")}</h1>
          <p>{tr("在同一处整理本地 PDF、云端论文和阅读笔记。", "Keep local PDFs, cloud papers, and reading notes together.")}</p>
        </div>
        <div className="library-heading-actions">
          {canExport && (
            <a className="button secondary" href="/api/v1/export?format=bibtex">
              <Download size={16} aria-hidden="true" /> {tr("导出全部云端收藏", "Export all saved cloud papers")}
            </a>
          )}
          <button className="button primary" type="button" disabled={uploading} onClick={() => input.current?.click()}>
            <Upload size={17} aria-hidden="true" /> {uploading ? tr("正在导入…", "Importing…") : tr("上传 PDF", "Upload PDF")}
          </button>
          <input ref={input} type="file" accept=".pdf,application/pdf" hidden onChange={(event) => void upload(event)} />
        </div>
      </header>
      <div className="library-filters">
        <div className="library-tabs" role="group" aria-label={tr("论文来源", "Paper source")}>
          {sources.map(({ value, icon: Icon, label }) => (
            <button
              type="button"
              key={value}
              className={query.source === value ? "selected" : ""}
              aria-pressed={query.source === value}
              onClick={() => updateQuery({ source: value })}
            >
              <Icon size={17} aria-hidden="true" /> {label} {collection && <span>{collection.counts[value]}</span>}
            </button>
          ))}
        </div>
        <div className="library-tools">
          <form className="library-search" onSubmit={submitSearch} role="search">
            <input
              type="search"
              value={search}
              onChange={(event) => {
                setSearch(event.target.value);
                if (!event.target.value && query.q) updateQuery({ q: "" });
              }}
              aria-label={tr("搜索论文库", "Search my library")}
              placeholder={tr("搜索标题、作者或笔记", "Search titles, authors, or notes")}
              maxLength={200}
            />
            <button className="button secondary" type="submit" aria-label={tr("搜索", "Search")}><Search size={18} aria-hidden="true" /></button>
          </form>
          <div className="library-options">
            <FolderTools folders={folders} selected={query.folder} select={(folder) => updateQuery({folder})} edit={edit} />
            <label>
              <input
                type="checkbox" checked={query.filter === "notes"}
                onChange={(event) => updateQuery({ filter: event.target.checked ? "notes" : "all" })}
              />
              <NotebookPen size={16} aria-hidden="true" /> {tr("有笔记", "With notes")}
            </label>
          </div>
        </div>
      </div>
      {notice && <p className={notice.error ? "library-error library-notice" : "library-notice"} role={notice.error ? "alert" : "status"}>{notice.message}</p>}
      {failed ? (
        <Failure label={tr("论文库暂时无法读取。", "Your library could not be loaded.")} retry={() => setRequestVersion((version) => version + 1)} />
      ) : !collection ? (
        <Loading label={tr("正在读取论文库…", "Loading your library…")} />
      ) : !collection.items.length ? (
        <Empty
          title={isFiltered ? tr("没有匹配的论文", "No matching papers") : tr("这里还没有论文", "No papers here yet")}
          body={isFiltered
            ? tr("可以调整关键词或筛选条件。", "Adjust your search terms or filters.")
            : tr("上传 PDF，或在「发现」中收藏云端论文。", "Upload a PDF or save a paper in Discover.")}
          action={query.folder ? (
            <button type="button" className="button secondary" onClick={() => updateQuery({folder: undefined})}>
              {tr("查看所有文件夹", "Browse all folders")}
            </button>
          ) : !isFiltered && query.source !== "cloud" ? (
            <button className="button secondary" type="button" disabled={uploading} onClick={() => input.current?.click()}>
              <Upload size={17} aria-hidden="true" /> {tr("上传 PDF", "Upload PDF")}
            </button>
          ) : undefined}
        />
      ) : (
        <>
          <div className="library-list">
            {collection.items.map((item) => item.kind === "local" ? (
              <article className="library-item" key={`local:${item.id}`}>
                <span className="library-item-icon local"><FileText size={23} aria-hidden="true" /></span>
                <div className="library-item-content">
                  <div className="library-item-meta">
                    <span>{tr("本地上传", "Local upload")}</span>
                    <span>{tr(`${item.pages} 页`, `${item.pages} pages`)} · {fileSize(item.byte_size)}</span>
                    {item.year && <span>{item.year}</span>}
                    {item.folder_id && <span>{paths.get(item.folder_id)}</span>}
                  </div>
                  <button className="result-title" type="button" onClick={() => setActivePaper(item)}>{item.title}</button>
                  <p>{item.note || item.authors.join(", ") || item.filename}</p>
                </div>
                <div className="library-local-actions">
                  {folders.length > 0 && <MoveButton item={item} title={item.title} edit={edit} />}
                  <button className="icon-button" type="button" title={tr("进入阅读", "Open reader")}
                    aria-label={tr(`进入阅读 ${item.title}`, `Open reader for ${item.title}`)} onClick={() => openLocalReader(item.id)}>
                    <BookOpen size={18} aria-hidden="true" />
                  </button>
                  <a className="icon-button" href={item.pdf_url} title={tr("下载 PDF", "Download PDF")} aria-label={tr(`下载 PDF：${item.title}`, `Download PDF: ${item.title}`)}>
                    <Download size={18} aria-hidden="true" />
                  </a>
                </div>
              </article>
            ) : (
              <CloudRow key={`cloud:${item.id}`} paper={item.paper} title={locale === "zh" ? item.paper.title_zh || item.paper.title : item.paper.title}
                path={item.folder_id ? paths.get(item.folder_id) : undefined}
                move={folders.length > 0 && <MoveButton item={item} title={item.paper.title} edit={edit} />}
                openPaper={openPaper} toggleSaved={toggleSaved} />
            ))}
          </div>
          <div className="library-pagination" aria-label={tr("论文库分页", "Library pagination")}>
            <p>
              {tr(
                `第 ${collection.offset + 1}–${collection.offset + collection.items.length} 条，共 ${collection.total} 条`,
                `${collection.offset + 1}–${collection.offset + collection.items.length} of ${collection.total}`,
              )}
            </p>
            <div>
              <button className="button secondary" type="button" disabled={query.offset === 0} onClick={() => updateQuery({ offset: Math.max(0, query.offset - PAGE_SIZE) })}>
                <ChevronLeft size={16} aria-hidden="true" /> {tr("上一页", "Previous")}
              </button>
              <button className="button secondary" type="button" disabled={!collection.has_more || collection.next_offset === null} onClick={() => {
                if (collection.next_offset !== null) updateQuery({ offset: collection.next_offset });
              }}>
                {tr("下一页", "Next")} <ChevronRight size={16} aria-hidden="true" />
              </button>
            </div>
          </div>
        </>
      )}
      {editor && <FolderEditor editor={editor} selected={query.folder} folders={folders} close={close} done={(next) => {
        close();
        setNotice({ message: editor.action === "new"
          ? tr("已创建文件夹。可在所有文件夹中选择论文并移入。", "Folder created. Move papers here from All folders.")
          : tr("文件夹已更新。", "Folders updated.") });
        if (next !== undefined) updateQuery({folder: next});
        else setRequestVersion((value) => value + 1);
      }} />}
      {activePaper && <LocalPaperDialog key={activePaper.id} paper={activePaper} close={closeDetails} onChanged={localChanged}
        openReader={() => { closeDetails(); openLocalReader(activePaper.id); }} />}
    </div>
  );
}

function CloudRow({ paper, title, openPaper, toggleSaved, path, move }: {
  path?: string;
  move: ReactNode;
  paper: Paper;
  title: string;
  openPaper: LibraryProps["openPaper"];
  toggleSaved: LibraryProps["toggleSaved"];
}) {
  const { locale, tr } = usePreferences();
  const [saving, setSaving] = useState(false);
  const action = tr("移出我的库", "Remove from my library");
  return (
    <article className="library-item">
      <span className="library-item-icon cloud"><Cloud size={23} aria-hidden="true" /></span>
      <div className="library-item-content">
        <div className="library-item-meta">
          <span>{tr("云端论文", "Cloud paper")}</span>
          {paper.venue && <span>{paper.venue}</span>}
          {paper.year > 0 && <span>{paper.year}</span>}
          {path && <span>{path}</span>}
        </div>
        <button className="result-title" type="button" onClick={() => openPaper(paper)}>{title}</button>
        <p>{paper.note || (locale === "zh" ? paper.summary_zh : paper.summary_en) || paper.authors.join(", ")}</p>
      </div>
      <div className="library-local-actions">
        {move}
        <button
          type="button" className="icon-button" aria-label={`${action}：${title}`} title={action}
          disabled={saving}
          onClick={async () => {
            setSaving(true);
            try {
              await toggleSaved(paper);
            } finally {
              setSaving(false);
            }
          }}
        >
          <Trash2 size={18} aria-hidden="true" />
        </button>
      </div>
    </article>
  );
}
