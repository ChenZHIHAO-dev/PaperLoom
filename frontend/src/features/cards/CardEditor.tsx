import { useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Upload,
  ImagePlus,
  Sparkles,
  X,
  ChevronLeft,
  ChevronRight,
  FileText,
  ChevronDown,
} from "lucide-react";
import { ApiError } from "../../shared/api";
import { createPortal } from "react-dom";
import { usePreferences } from "../settings/preferences";
import { assistCard, saveCard, tagSettings, type Card } from "./api";
import {
  noteForModel,
  metadataOf,
  bodyOf,
  splitNotes,
  tagsFrom,
  template,
} from "./markdown";
import { PaperEditor } from "./PaperEditor";
import "./editor.css";

type Props = {
  initial?: Partial<Card>;
  onClose: () => void;
  onSaved: (card: Card) => void;
};
type Tr = (zh: string, en: string) => string;

function requestError(error: unknown, tr: Tr) {
  if (error instanceof ApiError) {
    if (error.status === 401) return tr("请重新登录。", "Sign in again.");
    switch (error.code) {
      case "invalid_card_tags":
        return tr(
          "请填写 0–5 个不同的标签，每项不超过 32 字。",
          "Enter 0–5 distinct tags, up to 32 characters each.",
        );
      case "invalid_card_image":
      case "card_too_large":
        return tr(
          "请检查图片格式和大小。单张上限 5 MiB。",
          "Check the image format and size. Limit 5 MiB each.",
        );
      case "card_conflict":
        return tr(
          "论文已关联其他卡片，请检查重复记录。",
          "Check for another card linked to this paper.",
        );
      case "card_not_found":
        return tr(
          "找不到卡片或论文，请核对来源。",
          "Paper or card unavailable. Check the source.",
        );
      case "invalid_card":
        return tr(
          "请检查标题、年份、链接和正文。",
          "Check titles, year, URL and text.",
        );
      case "analysis_unconfigured":
      case "configuration_changed":
        return tr(
          "请在「我的」中检查个人模型配置。",
          "Check your model configuration in My.",
        );
      case "daily_budget_exhausted":
        return tr("今日模型额度已用完。", "Daily model allowance exhausted.");
      case "duplicate_request":
        return tr(
          "本次请求已提交，请勿重复发送。",
          "This request has already been submitted.",
        );
      case "material_unavailable":
      case "unsupported_card_source":
      case "invalid_card_request":
        return tr(
          "无法取得正文，请检查 arXiv / OpenReview 链接，或改用笔记。",
          "Check the arXiv / OpenReview link or use notes.",
        );
      case "invalid_model_response":
        return tr(
          "模型返回的草稿格式不完整，原内容已保留。",
          "Incomplete model output. Your text is intact.",
        );
    }
  }
  return tr(
    "请求未完成，请检查连接与配置。原内容已保留。",
    "Request failed. Check your connection and settings. Your text is intact.",
  );
}

function Preview({ image }: { image: File | string }) {
  const [url, setUrl] = useState("");
  useEffect(() => {
    if (typeof image === "string") return;
    const local = URL.createObjectURL(image);
    setUrl(local);
    return () => URL.revokeObjectURL(local);
  }, [image]);
  return (
    <img
      draggable={false}
      src={typeof image === "string" ? image : url || undefined}
      alt=""
    />
  );
}

type Photo = { key: string; source: File | string };

export function CardEditor({ initial = {}, onClose, onSaved }: Props) {
  const { tr } = usePreferences();
  const [card, setCard] = useState<Partial<Card>>({
    ...initial,
    title_zh: initial.title_zh || initial.title_en || "",
  });
  const [body, setBody] = useState(() => bodyOf(initial));
  const [tags, setTags] = useState(initial.tags?.join(", ") ?? "");
  const [options, setOptions] = useState<string[]>([]);
  const [photos, setPhotos] = useState<Photo[]>(
    () => initial.images?.map((source) => ({ source, key: source })) ?? [],
  );
  const [dirty, setDirty] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [choices, setChoices] = useState<ReturnType<typeof splitNotes>>([]);
  const [assistant, setAssistant] = useState<string | null>(null);
  const [target, setTarget] = useState<number | null>(null);
  const moving = useRef<number | null>(null);
  const files = useRef<HTMLInputElement>(null);
  const notes = useRef<HTMLInputElement>(null);
  const title = useRef<HTMLInputElement>(null);
  const extras = useRef<HTMLDetailsElement>(null);
  const counter = useRef(0);
  const picked = tagsFrom(tags);
  const live = initial.status === "published";
  function touch() {
    setDirty(true);
    setNotice("");
    setError("");
  }
  function update(fields: Partial<Card>) {
    touch();
    setCard((old) => ({ ...old, ...fields }));
    if (fields.tags) setTags(fields.tags.join(", "));
  }
  useEffect(() => {
    const last = document.activeElement as HTMLElement | null;
    title.current?.focus({ preventScroll: true });
    let current = true;
    tagSettings()
      .then((r) => {
        if (current) setOptions(r.tags);
      })
      .catch(() => {});
    return () => {
      current = false;
      last?.focus({ preventScroll: true });
    };
  }, []);
  useEffect(() => {
    if (!dirty && !busy) return;
    const warn = (e: BeforeUnloadEvent) => {
      e.preventDefault();
      e.returnValue = true;
    };
    window.addEventListener("beforeunload", warn);
    return () => window.removeEventListener("beforeunload", warn);
  }, [dirty, busy]);

  function close() {
    if (
      !busy &&
      (!dirty ||
        window.confirm(tr("放弃未保存的修改？", "Discard unsaved changes?")))
    )
      onClose();
  }
  function addImages(list: File[]) {
    if (!list.length || busy) return;
    if (
      photos.length + list.length > 5 ||
      list.some(
        (f) =>
          !["image/png", "image/jpeg", "image/webp"].includes(f.type) ||
          f.size > 5 * 1024 * 1024,
      )
    ) {
      return setError(
        tr(
          "最多 5 张 PNG、JPEG 或 WebP，单张不超过 5 MiB。",
          "Use up to five PNG, JPEG or WebP images, 5 MiB each.",
        ),
      );
    }
    const incoming = list.map((source) => ({
      source,
      key: String(++counter.current),
    }));
    touch();
    setPhotos((prev) => [...prev, ...incoming].slice(0, 5));
  }
  function move(from: number, to: number) {
    if (from === to || to < 0 || to >= photos.length || busy) return;
    const next = photos.slice();
    next.splice(to, 0, next.splice(from, 1)[0]);
    setPhotos(next);
    touch();
  }
  function importOne(markdown: string) {
    if (!markdown.trim())
      return setError(tr("笔记内容为空。", "The note is empty."));
    if (
      body.trim() &&
      !window.confirm(
        tr(
          "用这篇笔记替换正文及识别到的字段？",
          "Replace the text and recognized fields with this note?",
        ),
      )
    )
      return;
    update(metadataOf(markdown));
    setBody(markdown);
    setChoices([]);
    setAssistant(null);
    setNotice(
      tr(
        "已导入完整笔记，请在发布前移除私人内容。",
        "Full note imported. Remove private content before publishing.",
      ),
    );
  }
  async function loadFile(file?: File) {
    if (!file || busy) return;
    if (!/\.(md|markdown|txt)$/i.test(file.name) || file.size > 1048576)
      return setError(
        tr(
          "请选择不超过 1 MiB 的 Markdown 文件。",
          "Choose a Markdown file up to 1 MiB.",
        ),
      );
    try {
      const raw = new TextDecoder("utf-8", { fatal: true }).decode(
        await file.arrayBuffer(),
      );
      const list = splitNotes(raw);
      setError("");
      setAssistant(null);
      if (list.length > 1) setChoices(list);
      else importOne(raw);
    } catch {
      setError(
        tr("请检查文件是否为 UTF-8 编码。", "Please check the UTF-8 encoding."),
      );
    }
  }
  function openAI() {
    setChoices([]);
    setError("");
    setNotice("");
    setAssistant(
      assistant === null ? noteForModel({ label: "", text: body }) : null,
    );
  }
  async function generate() {
    if (busy || assistant === null) return;
    if (assistant.length > 100000)
      return setError(
        tr(
          "请将单篇笔记缩短至 10 万字以内。",
          "Limit notes to 100,000 characters.",
        ),
      );
    setBusy(true);
    setError("");
    try {
      const result = await assistCard({
        markdown: assistant.trim(),
        url: card.url?.trim() || "",
        title_zh: card.title_zh ?? "",
        title_en: card.title_en ?? "",
      });
      const fields: Partial<Card> = {};
      if (!card.title_zh) fields.title_zh = result.title_zh;
      if (!card.title_en) fields.title_en = result.title_en;
      if (!card.venue) fields.venue = result.venue;
      if (!card.year) fields.year = result.year;
      if (!picked.length) fields.tags = result.tags?.slice(0, 5);
      update(fields);
      setBody(bodyOf(result));
      setAssistant(null);
      setNotice(
        tr(
          "已填入 AI 草稿，请核对实验条件与数据。",
          "AI draft ready. Check the experiments and figures.",
        ),
      );
    } catch (e) {
      setError(requestError(e, tr));
    } finally {
      setBusy(false);
    }
  }
  async function save(status: Card["status"]) {
    if (busy) return;
    if (!card.title_zh?.trim()) {
      title.current?.focus();
      return setError(tr("请填写标题。", "Add a title."));
    }
    if (status === "published" && !body.trim())
      return setError(tr("请填写正文。", "Write the post before publishing."));
    if (picked.length > 5 || picked.some((t) => t.length > 32)) {
      if (extras.current) extras.current.open = true;
      return setError(
        tr(
          "最多 5 个标签，每项不超过 32 字。",
          "Use up to five tags of 32 characters each.",
        ),
      );
    }
    if (
      live &&
      status !== "published" &&
      !window.confirm(
        tr("确认从首页下架这篇作品？", "Remove this post from Featured?"),
      )
    )
      return;
    const uploads: File[] = [];
    const keep_images: string[] = [];
    const image_order = photos.map(({ source }) => {
      if (typeof source === "string") {
        keep_images.push(source);
        return source;
      }
      return "new:" + (uploads.push(source) - 1);
    });
    setBusy(true);
    setError("");
    try {
      const saved = await saveCard(
        initial.id,
        {
          paper_id: initial.paper_id,
          title_zh: card.title_zh.trim(),
          title_en: card.title_en?.trim() || "",
          tags: picked,
          year: card.year || null,
          venue: card.venue?.trim() || "",
          url: card.url?.trim() || "",
          status,
          markdown: body,
          keep_images,
          image_order,
        },
        uploads,
      );
      setDirty(false);
      onSaved(saved);
    } catch (e) {
      if (extras.current) extras.current.open = true;
      setError(requestError(e, tr));
    } finally {
      setBusy(false);
    }
  }

  return createPortal(
    <div
      className="pl-compose"
      data-busy={busy}
      data-dirty={dirty}
      onDragOverCapture={(e) => {
        if (e.dataTransfer.types.includes("Files")) {
          e.preventDefault();
          e.stopPropagation();
        }
      }}
      onDropCapture={(e) => {
        if (!e.dataTransfer.files.length) return;
        e.preventDefault();
        e.stopPropagation();
        const list = Array.from(e.dataTransfer.files);
        const docs = list.filter((f) => /\.(md|markdown|txt)$/i.test(f.name));
        if (docs.length > 1)
          return setError(
            tr(
              "请每次导入一份 Markdown 文件。",
              "Drop one Markdown file at a time.",
            ),
          );
        if (docs.length) void loadFile(docs[0]);
        addImages(list.filter((f) => !docs.includes(f)));
      }}
      onPasteCapture={(e) => {
        const list = Array.from(e.clipboardData.files).filter((f) =>
          f.type.startsWith("image/"),
        );
        if (list.length) {
          e.stopPropagation();
          e.preventDefault();
          addImages(list);
        }
      }}
    >
      <header>
        <div className="pc-width">
          <button
            type="button"
            className="pc-back"
            disabled={busy}
            onClick={close}
          >
            <ArrowLeft size={20} />
            {tr("返回", "Back")}
          </button>
          <h1>
            {initial.id
              ? tr("编辑作品", "Edit post")
              : tr("发布作品", "Create post")}
          </h1>
          <span>PaperLoom</span>
        </div>
      </header>
      <div className="pc-scroll">
        <fieldset disabled={busy} className="pc-width pc-main">
          <section className="pc-photos">
            <div className="pc-label">
              <strong>
                {tr("配图", "Figures")} <small>{photos.length} / 5</small>
              </strong>
              <small>
                {tr(
                  "首图为封面 · 拖动调整顺序",
                  "First image is the cover · Drag to reorder",
                )}
              </small>
            </div>
            <div className="pc-strip">
              {photos.map(({ source, key }, i) => (
                <div
                  className="pc-photo"
                  key={key}
                  draggable
                  data-over={target === i}
                  onDragStart={(e) => {
                    moving.current = i;
                    e.dataTransfer.setData("text/plain", String(i));
                    e.dataTransfer.effectAllowed = "move";
                  }}
                  onDragOver={(e) => {
                    if (moving.current !== null) {
                      e.preventDefault();
                      setTarget(i);
                    }
                  }}
                  onDrop={(e) => {
                    if (moving.current !== null) {
                      e.preventDefault();
                      move(moving.current, i);
                      moving.current = null;
                      setTarget(null);
                    }
                  }}
                  onDragEnd={() => {
                    moving.current = null;
                    setTarget(null);
                  }}
                >
                  <Preview image={source} />
                  {i === 0 && <span>{tr("封面", "Cover")}</span>}
                  <button
                    type="button"
                    aria-label={tr("删除图片 ", "Remove figure ") + (i + 1)}
                    onClick={() => {
                      touch();
                      setPhotos(photos.filter((p) => p.key !== key));
                    }}
                  >
                    <X size={17} />
                  </button>
                  <div>
                    {i > 0 && (
                      <button
                        type="button"
                        className="pc-left"
                        aria-label={tr("左移图片 ", "Move left ") + (i + 1)}
                        onClick={() => move(i, i - 1)}
                      >
                        <ChevronLeft size={19} />
                      </button>
                    )}
                    {i + 1 < photos.length && (
                      <button
                        type="button"
                        aria-label={tr("右移图片 ", "Move right ") + (i + 1)}
                        onClick={() => move(i, i + 1)}
                      >
                        <ChevronRight size={19} />
                      </button>
                    )}
                  </div>
                </div>
              ))}
              {photos.length < 5 && (
                <button
                  type="button"
                  className="pc-upload"
                  onClick={() => files.current?.click()}
                >
                  <ImagePlus size={24} />
                  {tr("添加图片", "Add figures")}
                  {!photos.length && (
                    <small>
                      {tr(
                        "点击、拖拽或粘贴图片 · 单张 ≤ 5 MiB",
                        "Click, drop or paste · 5 MiB per image",
                      )}
                    </small>
                  )}
                </button>
              )}
              <input
                hidden
                ref={files}
                type="file"
                multiple
                accept="image/png,image/jpeg,image/webp"
                onChange={(e) => {
                  addImages(Array.from(e.target.files || []));
                  e.target.value = "";
                }}
              />
            </div>
          </section>
          <div className="pc-title">
            <input
              ref={title}
              value={card.title_zh ?? ""}
              aria-label={tr("标题", "Title")}
              placeholder={tr("填写作品标题", "Add a title")}
              maxLength={150}
              onChange={(e) => update({ title_zh: e.target.value })}
            />
            <small>{card.title_zh?.length || 0} / 150</small>
          </div>
          <div className="pc-tools">
            <button type="button" onClick={() => notes.current?.click()}>
              <Upload size={17} />
              {tr("上传 .md 文件", "Upload .md")}
            </button>
            <input
              hidden
              type="file"
              ref={notes}
              accept=".md,.markdown,.txt"
              onChange={(e) => {
                void loadFile(e.target.files?.[0]);
                e.target.value = "";
              }}
            />
            <button
              type="button"
              onClick={() => {
                if (
                  body.trim() &&
                  !window.confirm(
                    tr(
                      "替换正文为三段式模板？",
                      "Replace the body with the template?",
                    ),
                  )
                )
                  return;
                touch();
                setBody(template.slice(template.indexOf("## ")));
                setAssistant(null);
              }}
            >
              <FileText size={17} />
              {tr("插入模板", "Insert template")}
            </button>
            <button
              type="button"
              onClick={openAI}
              aria-expanded={assistant !== null}
            >
              <Sparkles size={17} />
              {tr("AI 草稿", "AI draft")}
            </button>
          </div>
          {choices.length > 0 && (
            <section className="pc-panel">
              <div className="pc-label">
                <strong>{tr("选择一篇导入", "Choose one paper")}</strong>
                <button type="button" onClick={() => setChoices([])}>
                  {tr("取消", "Cancel")}
                </button>
              </div>
              <div className="pc-choices">
                {choices.map((n, i) => (
                  <button
                    type="button"
                    key={i}
                    onClick={() => importOne(n.text)}
                  >
                    {n.label}
                  </button>
                ))}
              </div>
            </section>
          )}
          {assistant !== null && (
            <section className="pc-panel">
              <label>
                {tr("原文链接", "Paper URL")}
                <input
                  type="url"
                  value={card.url ?? ""}
                  placeholder="arXiv / OpenReview"
                  onChange={(e) => update({ url: e.target.value })}
                />
              </label>
              <label>
                {tr("发送的笔记", "Notes to send")}
                <textarea
                  rows={5}
                  placeholder={tr(
                    "留空将读取链接材料",
                    "Leave blank to use the linked paper",
                  )}
                  value={assistant}
                  onChange={(e) => setAssistant(e.target.value)}
                />
              </label>
              <small>
                {tr(
                  "仅发送标题和这篇笔记或链接材料。使用 1 次个人模型额度，生成后替换正文。",
                  "Send the title and this note or source only. Uses one personal request and replaces the body.",
                )}
              </small>
              <div className="pc-tools">
                <button type="button" onClick={openAI}>
                  {tr("取消", "Cancel")}
                </button>
                <button
                  type="button"
                  disabled={!assistant.trim() && !card.url?.trim()}
                  onClick={generate}
                >
                  {busy
                    ? tr("生成中…", "Generating…")
                    : tr("确认生成", "Confirm generation")}
                </button>
              </div>
            </section>
          )}
          <div className="pc-editor" inert={busy}>
            <PaperEditor
              value={body}
              onChange={(text) => {
                setBody(text);
                touch();
              }}
              onImages={addImages}
              onMarkdownFile={loadFile}
            />
          </div>
          <details className="pc-meta" ref={extras}>
            <summary>
              <strong>{tr("论文信息", "Paper details")}</strong>
              <small>
                {[card.venue, card.year, ...picked]
                  .filter(Boolean)
                  .join(" · ") || tr("选填", "Optional")}
              </small>
              <ChevronDown size={18} />
            </summary>
            <div className="pc-meta-body">
              <label>
                {tr("英文原标题", "Original English title")}
                <input
                  maxLength={500}
                  value={card.title_en ?? ""}
                  onChange={(e) => update({ title_en: e.target.value })}
                />
              </label>
              <div className="pc-row">
                <label>
                  {tr("会议 / 平台", "Venue / platform")}
                  <input
                    maxLength={120}
                    value={card.venue ?? ""}
                    onChange={(e) => update({ venue: e.target.value })}
                  />
                </label>
                <label>
                  {tr("年份", "Year")}
                  <input
                    type="number"
                    min={1900}
                    max={2100}
                    value={card.year ?? ""}
                    onChange={(e) =>
                      update({
                        year: e.target.value ? Number(e.target.value) : null,
                      })
                    }
                  />
                </label>
              </div>
              <label>
                {tr("原文链接", "Paper URL")}
                <input
                  type="url"
                  maxLength={2048}
                  placeholder="https://"
                  value={card.url ?? ""}
                  onChange={(e) => update({ url: e.target.value })}
                />
              </label>
              <label>
                {tr("技术标签 · 最多 5 个", "Tags · up to five")}
                <input
                  placeholder={tr("用逗号分隔", "Separate with commas")}
                  value={tags}
                  onChange={(e) => {
                    touch();
                    setTags(e.target.value);
                  }}
                />
              </label>
              <div className="pc-tags">
                {options.map((t) => {
                  const remaining = picked.filter(
                    (p) => p.toLowerCase() !== t.toLowerCase(),
                  );
                  const selected = remaining.length < picked.length;
                  return (
                    <button
                      type="button"
                      key={t}
                      aria-pressed={selected}
                      disabled={!selected && picked.length >= 5}
                      onClick={() => {
                        touch();
                        setTags(
                          (selected ? remaining : [...picked, t]).join(", "),
                        );
                      }}
                    >
                      {t}
                    </button>
                  );
                })}
              </div>
            </div>
          </details>
        </fieldset>
      </div>
      <footer>
        <div className="pc-width">
          {error ? (
            <p role="alert">{error}</p>
          ) : (
            <p role="status">
              {notice || tr("发布后所有访客可见", "Published posts are public")}
            </p>
          )}
          {initial.id && initial.status !== "archived" && (
            <button
              type="button"
              disabled={busy}
              onClick={() => save("archived")}
            >
              {tr("归档", "Archive")}
            </button>
          )}
          <button
            type="button"
            className="button secondary"
            disabled={busy}
            onClick={() => save("draft")}
          >
            {live ? tr("下架为草稿", "Withdraw") : tr("存草稿", "Save draft")}
          </button>
          <button
            type="button"
            className="button primary"
            disabled={busy}
            onClick={() => save("published")}
          >
            {live ? tr("更新作品", "Update") : tr("发布作品", "Publish post")}
          </button>
        </div>
      </footer>
    </div>,
    document.body,
  );
}
