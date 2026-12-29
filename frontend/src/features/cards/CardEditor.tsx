import { useCallback, useEffect, useRef, useState } from "react";
import {
  ArrowLeft,
  Upload,
  ImagePlus,
  Sparkles,
  X,
  ChevronLeft,
  ChevronRight,
  FileText,
  PanelRightClose,
  PanelRightOpen,
  NotebookTabs,
  AlignLeft,
  WandSparkles,
  Plus,
} from "lucide-react";
import { ConfirmDialog, type ConfirmOptions } from "../../shared/ConfirmDialog";
import { Dialog } from "../../shared/Dialog";
import type { AssistAction } from "./api";
import { CardMarkdown } from "./CardMarkdown";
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
  const [confirm, setConfirm] = useState<ConfirmOptions | null>(null);
  const [panel, setPanel] = useState<"info" | "ai">("info");
  const [mobile, setMobile] = useState(
    () => window.matchMedia("(max-width:768px)").matches,
  );
  const [collapsed, setCollapsed] = useState(false);
  const [drawer, setDrawer] = useState(false);
  const [suggestion, setSuggestion] = useState<Partial<Card> | null>(null);
  const [pending, setPending] = useState<AssistAction | null>(null);
  const insertRef = useRef<((value: string) => void) | null>(null);
  const hideDrawer = useCallback(() => setDrawer(false), []);
  const clearChoices = useCallback(() => setChoices([]), []);
  const sending = busy || pending !== null;
  const visible = mobile ? drawer : !collapsed;
  function show(tab: "info" | "ai") {
    setPanel(tab);
    if (mobile) setDrawer(true);
    else setCollapsed(false);
  }
  useEffect(() => {
    const query = window.matchMedia("(max-width:768px)");
    const sync = () => {
      setMobile(query.matches);
      setDrawer(false);
    };
    query.addEventListener("change", sync);
    return () => query.removeEventListener("change", sync);
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(""), 4500);
    return () => clearTimeout(timer);
  }, [notice]);
  function ask(options: ConfirmOptions) {
    setConfirm({
      ...options,
      onConfirm: () => {
        setConfirm(null);
        options.onConfirm();
      },
    });
  }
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
  function close() {
    if (sending || confirm) return;
    if (drawer) {
      hideDrawer();
      return;
    }
    if (choices.length) {
      clearChoices();
      return;
    }
    if (!dirty) return onClose();
    ask({
      title: tr("离开创作页？", "Leave the editor?"),
      description: live
        ? tr(
            "放弃修改会保留已发布的版本。存为草稿会将作品从发现页下架。",
            "Discard changes to keep the live version. Saving a draft removes the post from Discover.",
          )
        : tr(
            "保存后可在草稿箱继续编辑。",
            "Save changes to continue editing in My space → Drafts.",
          ),
      cancelLabel: tr("继续编辑", "Keep editing"),
      alternative: {
        label: tr("直接放弃", "Discard"),
        danger: true,
        action: () => {
          setConfirm(null);
          onClose();
        },
      },
      confirmLabel: live
        ? tr("下架并存草稿", "Withdraw and save")
        : tr("保存草稿并离开", "Save draft and leave"),
      onConfirm: () => void save("draft", true),
    });
  }
  useEffect(() => {
    window.addEventListener("paperloom:leave-composer", close);
    return () => window.removeEventListener("paperloom:leave-composer", close);
  });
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
    if (!visible || panel !== "info")
      setNotice(tr("已添加配图", "Figures added"));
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
    if (body.trim() || card.title_zh?.trim()) {
      return ask({
        title: tr("导入笔记？", "Import note?"),
        description: tr(
          "将替换当前正文和笔记中可识别的论文信息，保留已添加的配图。",
          "Replace the body and recognized fields while keeping your figures.",
        ),
        danger: true,
        confirmLabel: tr("替换正文", "Replace text"),
        onConfirm: () => applyFile(markdown),
      });
    }
    applyFile(markdown);
  }
  function applyFile(markdown: string) {
    setSuggestion(null);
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
  const material = assistant ?? noteForModel({ label: "", text: body });
  async function generate(action: AssistAction) {
    if (sending) return;
    if (material.length > 100000)
      return setError(
        tr(
          "请将发送的笔记缩短至 10 万字以内。",
          "Limit notes to 100,000 characters.",
        ),
      );
    setPending(action);
    setError("");
    setNotice("");
    try {
      const result = await assistCard({
        action,
        markdown: material,
        url: card.url?.trim() || "",
        title_zh: card.title_zh ?? "",
        title_en: card.title_en ?? "",
      });
      if (!bodyOf(result).trim())
        return setError(tr("没有可用的生成结果。", "No text was returned."));
      setSuggestion(result);
      if (!visible || panel !== "ai")
        setNotice(tr("AI 结果已就绪", "Your AI result is ready"));
    } catch (e) {
      setError(requestError(e, tr));
    } finally {
      setPending(null);
    }
  }
  function applySuggestion(replace: boolean) {
    if (!suggestion) return;
    const text = bodyOf(suggestion);
    if (replace && body.trim()) {
      ask({
        title: tr("替换全文？", "Replace the entire post?"),
        description: tr(
          "AI 结果将替换现有正文，保留已填写的标题和论文信息。",
          "Replace the body and keep the existing title and metadata.",
        ),
        danger: true,
        confirmLabel: tr("替换全文", "Replace all"),
        onConfirm: () => useResult(text, true, suggestion),
      });
    } else useResult(text, replace, suggestion);
  }
  function useResult(text: string, replace: boolean, result: Partial<Card>) {
    const fields: Partial<Card> = {};
    if (!card.title_zh && result.title_zh) fields.title_zh = result.title_zh;
    if (!card.title_en && result.title_en) fields.title_en = result.title_en;
    if (!card.venue && result.venue) fields.venue = result.venue;
    if (!card.year && result.year) fields.year = result.year;
    if (!picked.length && result.tags) fields.tags = result.tags.slice(0, 5);
    update(fields);
    if (replace || !body.trim()) setBody(text);
    else if (insertRef.current) insertRef.current(text);
    else setBody((previous) => previous + "\n\n" + text);
    setAssistant(null);
    setSuggestion(null);
    hideDrawer();
  }
  async function save(status: Card["status"], approved = false) {
    if (sending) return;
    if (!card.title_zh?.trim()) {
      title.current?.focus();
      return setError(tr("请填写标题。", "Add a title."));
    }
    if (status === "published" && !body.trim())
      return setError(tr("请填写正文。", "Write the post before publishing."));
    if (picked.length > 5 || picked.some((t) => t.length > 32)) {
      show("info");
      return setError(
        tr(
          "最多 5 个标签，每项不超过 32 字。",
          "Use up to five tags of 32 characters each.",
        ),
      );
    }
    if (!approved && (status === "archived" || (live && status === "draft"))) {
      return ask({
        title:
          status === "archived"
            ? tr("归档这篇作品？", "Archive this post?")
            : tr("下架为草稿？", "Withdraw to drafts?"),
        description: live
          ? tr(
              "作品将从发现页移除，之后可在我的空间重新发布。",
              "Remove this post from Discover. You can publish it again in My space.",
            )
          : tr(
              "归档后仍可在我的空间打开和编辑。",
              "You can still open and edit archived posts in My space.",
            ),
        danger: true,
        confirmLabel:
          status === "archived"
            ? tr("确认归档", "Archive")
            : tr("确认下架", "Withdraw"),
        onConfirm: () => void save(status, true),
      });
    }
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
      show("info");
      setError(requestError(e, tr));
    } finally {
      setBusy(false);
    }
  }

  function insertTemplate() {
    const text = template.slice(template.indexOf("## "));
    if (!body.trim()) setBody(text);
    else if (insertRef.current) insertRef.current(text);
    else setBody((prev) => prev + "\n\n" + text);
    touch();
  }
  const feedback = error ? (
    <div className="pc-feedback" role="alert">
      {error}
      <button aria-label={tr("关闭", "Dismiss")} onClick={() => setError("")}>
        <X size={16} />
      </button>
    </div>
  ) : notice ? (
    <div className="pc-feedback" role="status">
      {notice}
    </div>
  ) : null;
  const aiActions = [
    ["draft", Sparkles, tr("AI 生成三段式草稿", "Draft three sections")],
    ["summary", AlignLeft, tr("提炼摘要", "Summarize")],
    ["format", WandSparkles, tr("优化排版", "Format Markdown")],
  ] as const;
  const tools = (
    <>
      {!visible && (
        <button
          className="pc-shortcut"
          onClick={() => show("info")}
          title={tr("封面与信息", "Cover & details")}
          aria-label={tr("封面与信息", "Cover & details")}
        >
          <NotebookTabs size={17} />
          <span>{tr("封面与信息", "Cover & details")}</span>
        </button>
      )}
      {!visible && (
        <button
          className="pc-shortcut"
          onClick={() => show("ai")}
          title={tr("AI 助手", "AI assistant")}
          aria-label={tr("AI 助手", "AI assistant")}
        >
          <Sparkles size={17} />
          <span>{tr("AI 助手", "AI assistant")}</span>
        </button>
      )}
      {!mobile && !visible && (
        <button
          className="pc-shortcut"
          onClick={() => show(panel)}
          aria-label={tr("展开侧栏", "Expand sidebar")}
        >
          <PanelRightOpen size={18} />
        </button>
      )}
    </>
  );
  const sidebar = (
    <aside className="pc-side">
      <div className="pc-tabs">
        <button
          aria-pressed={panel === "info"}
          onClick={() => setPanel("info")}
        >
          <NotebookTabs size={16} />
          {tr("封面与信息", "Cover & details")}
        </button>
        <button aria-pressed={panel === "ai"} onClick={() => setPanel("ai")}>
          <Sparkles size={16} />
          {tr("AI 助手", "AI assistant")}
        </button>
        {!mobile && (
          <button
            className="pc-fold"
            aria-label={tr("收起侧栏", "Collapse sidebar")}
            title={tr("收起侧栏", "Collapse sidebar")}
            onClick={() => setCollapsed(true)}
          >
            <PanelRightClose size={18} />
          </button>
        )}
      </div>
      {mobile && feedback}
      <div className="pc-side-scroll" key={panel}>
        {panel === "info" ? (
          <fieldset className="pc-info" disabled={sending}>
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

            <small>
              {tr(
                "仅标题和正文必填，作品发布后公开可见。",
                "Only title and body are required. Published posts are public.",
              )}
            </small>
            {initial.id && initial.status !== "archived" && (
              <button
                type="button"
                className="button secondary"
                onClick={() => save("archived")}
              >
                {tr("归档作品", "Archive post")}
              </button>
            )}
          </fieldset>
        ) : (
          <div className="pc-assistant">
            <label>
              {tr("论文链接", "Paper URL")}
              <input
                type="url"
                maxLength={2048}
                placeholder="arXiv / OpenReview"
                value={card.url ?? ""}
                onChange={(e) => update({ url: e.target.value })}
                disabled={sending}
              />
            </label>
            <details>
              <summary>
                {tr("查看发送的正文", "Check text to send")} · {material.length}
              </summary>
              <textarea
                aria-label={tr("发送的笔记", "Notes to send")}
                rows={6}
                value={material}
                onChange={(e) => setAssistant(e.target.value)}
                disabled={sending}
              />
              {assistant !== null && (
                <button onClick={() => setAssistant(null)}>
                  {tr("恢复使用当前正文", "Use current body")}
                </button>
              )}
            </details>
            <small>
              {tr(
                "每次生成消耗一次个人额度。发送前请核对标题和正文。正文为空时使用论文链接。",
                "Each action sends the title and text to your model and uses one request. Empty text uses the paper link.",
              )}
            </small>
            <div className="pc-actions">
              {aiActions.map(([key, Icon, label]) => (
                <button
                  key={key}
                  type="button"
                  disabled={
                    sending ||
                    (!material.trim() &&
                      (key === "format" || !card.url?.trim()))
                  }
                  onClick={() => generate(key)}
                >
                  <Icon size={17} />
                  {pending === key ? tr("生成中…", "Generating…") : label}
                </button>
              ))}
            </div>
            {suggestion && (
              <section className="pc-result">
                <strong>{tr("生成结果", "Result")}</strong>
                <CardMarkdown text={bodyOf(suggestion)} />
                <div>
                  <button
                    className="button primary"
                    disabled={sending}
                    onClick={() => applySuggestion(false)}
                  >
                    <Plus size={16} />
                    {tr("插入正文", "Insert")}
                  </button>
                  <button
                    className="button secondary"
                    disabled={sending}
                    onClick={() => applySuggestion(true)}
                  >
                    {tr("替换全文", "Replace all")}
                  </button>
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </aside>
  );
  return createPortal(
    <div
      className="pl-compose"
      data-busy={sending}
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
      <header className="pc-heading">
        <button
          className="pc-back"
          disabled={sending}
          onClick={close}
          aria-label={tr("返回", "Back")}
        >
          <ArrowLeft size={20} />
          <span>{tr("返回", "Back")}</span>
        </button>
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
          <button
            type="button"
            className="pc-import"
            aria-label={tr("上传 .md", "Upload .md")}
            title={tr("上传 .md", "Upload .md")}
            disabled={sending}
            onClick={() => notes.current?.click()}
          >
            <Upload size={17} />
            <span>{tr("上传 .md", "Upload .md")}</span>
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
            className="pc-import"
            aria-label={tr("插入模板", "Insert template")}
            title={tr("插入模板", "Insert template")}
            disabled={sending}
            onClick={insertTemplate}
          >
            <FileText size={17} />
            <span>{tr("插入模板", "Insert template")}</span>
          </button>
          <button
            className="button secondary"
            disabled={sending}
            onClick={() => save("draft")}
          >
            {live ? tr("下架为草稿", "Withdraw") : tr("存草稿", "Save draft")}
          </button>
          <button
            className="button primary"
            disabled={sending}
            onClick={() => save("published")}
          >
            {live ? tr("更新作品", "Update") : tr("发布作品", "Publish")}
          </button>
        </div>
      </header>
      {!drawer && feedback}
      <div className="pc-workbench">
        <div className="pc-editor" inert={busy}>
          <PaperEditor
            value={body}
            onChange={(text) => {
              setBody(text);
              touch();
            }}
            tools={tools}
            insertRef={insertRef}
            onImages={addImages}
            onMarkdownFile={loadFile}
          />
        </div>
        {visible &&
          (mobile ? (
            <Dialog
              label={tr("创作助手", "Post tools")}
              className="pc-drawer"
              onClose={hideDrawer}
            >
              {sidebar}
            </Dialog>
          ) : (
            sidebar
          ))}
      </div>
      {choices.length > 0 && (
        <Dialog
          className="pc-picker"
          label={tr("选择一篇导入", "Choose one paper")}
          onClose={clearChoices}
        >
          <h2>{tr("选择一篇导入", "Choose one paper")}</h2>
          <div className="pc-choices">
            {choices.map((n, i) => (
              <button type="button" key={i} onClick={() => importOne(n.text)}>
                {n.label}
              </button>
            ))}
          </div>
        </Dialog>
      )}
      {confirm && (
        <ConfirmDialog {...confirm} onClose={() => setConfirm(null)} />
      )}
    </div>,
    document.body,
  );
}
