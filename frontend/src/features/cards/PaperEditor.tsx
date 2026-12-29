import { useEffect, useRef, useState } from "react";
import type Vditor from "vditor";
import { Columns2, Eye, PencilLine } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import { CardMarkdown } from "./CardMarkdown";
import "./paper-editor.css";

type Props = {
  tools?: React.ReactNode;
  insertRef?: React.MutableRefObject<((markdown: string) => void) | null>;
  value: string;
  onChange: (markdown: string) => void;
  onImages: (files: File[]) => void;
  onMarkdownFile?: (file: File) => void;
};

// Vditor installs global styles, keyboard listeners and plug-ins. Keep these in a
// separate document and block network media, inline scripts, frames and forms.
// The document is constant: manuscript text enters only via Vditor.setValue.
type Mode = "ir" | "sv" | "preview";
const initialEditorMode = () =>
  window.matchMedia("(max-width: 768px)").matches ? "ir" : "sv";
const frame = `<!doctype html><html><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data: blob:; font-src 'self' data:">
<link rel="stylesheet" href="/vditor/dist/index.css">
<style>
html,body,#writer {margin:0;height:100%;box-sizing:border-box}
#writer {border:0;border-radius:0;font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif}
#writer .vditor-toolbar {padding:3px 12px!important;flex-wrap:wrap}
#writer .vditor-content {min-height:0}
#writer .vditor-ir > .vditor-reset {padding:20px 32px 44px 44px!important}
#writer .vditor-preview,#writer textarea.vditor-sv {flex:1 1 0;min-width:0;margin:0;box-sizing:border-box}
#writer .vditor-ir,#writer .vditor-preview {scrollbar-gutter:stable}
#writer .vditor-sv,#writer .vditor-preview .vditor-reset {padding:20px clamp(20px,2vw,34px) 44px!important}
#writer .vditor-preview .vditor-reset {max-width:880px!important}
#writer textarea.vditor-sv {tab-size:2;white-space:pre-wrap;overflow-wrap:anywhere;text-indent:0}
#writer .vditor-toolbar__item {padding:0 2px}
#writer .vditor-toolbar__item>button {width:34px;height:36px}
#writer .vditor-reset {font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.8;overflow-wrap:anywhere}
#writer textarea.vditor-sv {font-family:ui-monospace,Consolas,monospace;line-height:1.65}
#writer img,#writer [data-type=html-block] .vditor-ir__preview, #writer .vditor-toolbar__item:has([data-type=edit-mode]) {display:none}
@media(max-width:540px) {
 #writer .vditor-toolbar {display:flex;justify-content:space-between;padding:0 4px!important}
 #writer .vditor-toolbar__item:has([data-type=undo],[data-type=redo],[data-type=italic]) {display:none}
 #writer .vditor-toolbar__item {flex-shrink:0;padding:0}
 #writer .vditor-toolbar__item>button {width:44px;height:44px}
 #writer .vditor-ir>.vditor-reset {padding:14px 14px 36px 36px!important}
 #writer .vditor-sv,#writer .vditor-preview .vditor-reset {padding:14px 12px 36px!important}
}
</style></head><body>
<div id="writer"></div>
<script id="vditorIconScript" src="/vditor/dist/js/icons/ant.js"></script>
<script src="/vditor/dist/index.min.js"></script>
</body></html>`;

function theme() {
  return document.documentElement.dataset.theme === "dark"
    ? (["dark", "dark", "github-dark"] as const)
    : (["classic", "light", "github"] as const);
}

export function PaperEditor(props: Props) {
  const { locale, tr } = usePreferences();
  const [mode, setMode] = useState<Mode>(initialEditorMode);
  const editableMode = useRef<"ir" | "sv">(mode === "ir" ? "ir" : "sv");
  const hasCaret = useRef(false);
  const [status, setStatus] = useState<"loading" | "ready" | "error">(
    "loading",
  );
  const latest = useRef(props);
  latest.current = props;
  const editor = useRef<Vditor | null>(null);
  const last = useRef(props.value);
  const iframe = useRef<HTMLIFrameElement>(null);
  useEffect(() => {
    if (editor.current && last.current !== props.value) {
      last.current = props.value;
      editor.current.setValue(props.value, true);
      hasCaret.current = false;
    }
  }, [props.value]);

  useEffect(() => {
    const ref = props.insertRef;
    if (!ref) return;
    ref.current = (markdown) => {
      if (!markdown.trim()) return;
      const api = editor.current;
      if (!api || !hasCaret.current || mode === "preview") {
        const original = latest.current.value;
        latest.current.onChange(
          original + (original.trim() ? "\n\n" : "") + markdown,
        );
        return;
      }
      // Vditor has separate insertion APIs for the plain source and IR DOM.
      // Collapse the selection first so adding an answer never erases prose.
      if (api.getCurrentMode() === "sv") {
        const source = api.vditor.sv!.element;
        source.setSelectionRange(source.selectionEnd, source.selectionEnd);
        api.insertValue(markdown);
      } else {
        const selection = iframe.current?.contentWindow?.getSelection();
        if (selection?.rangeCount) selection.collapseToEnd();
        api.insertMD(markdown);
        const next = api.getValue();
        if (next !== last.current) {
          last.current = next;
          latest.current.onChange(next);
        }
      }
    };
    return () => {
      ref.current = null;
    };
  }, [props.insertRef, mode]);

  useEffect(() => {
    const observer = new MutationObserver(() => {
      const [base, content, code] = theme();
      editor.current?.setTheme(base, content, code);
    });
    observer.observe(document.documentElement, {
      attributeFilter: ["data-theme"],
    });
    return () => {
      observer.disconnect();
      editor.current = null;
    };
  }, []);

  function mount(element: HTMLIFrameElement) {
    const win = element.contentWindow as
      (Window & { Vditor?: typeof Vditor }) | null;
    const doc = element.contentDocument;
    if (!win?.Vditor || !doc) {
      setStatus("error");
      return;
    }
    doc.documentElement.lang = locale === "zh" ? "zh-CN" : "en";
    const active = () => iframe.current?.contentDocument === doc;
    const publish = (markdown: string) => {
      if (!active() || !editor.current || markdown === last.current) return;
      last.current = markdown;
      latest.current.onChange(markdown);
    };
    function accept(files: FileList, event: Event) {
      event.preventDefault();
      event.stopImmediatePropagation();
      const note = [...files].find((f) => /\.(md|markdown|txt)$/i.test(f.name));
      if (note) latest.current.onMarkdownFile?.(note);
      else latest.current.onImages([...files]);
    }
    doc.addEventListener(
      "paste",
      (event) => {
        const data = event.clipboardData;
        if (data?.files.length) accept(data.files, event);
      },
      true,
    );
    doc.addEventListener("dragover", (event) => event.preventDefault(), true);
    doc.addEventListener(
      "drop",
      (event) => {
        if (event.dataTransfer?.files.length)
          accept(event.dataTransfer.files, event);
      },
      true,
    );
    doc.addEventListener(
      "click",
      (event) => {
        if ((event.target as Element).closest("a")) event.preventDefault();
      },
      true,
    );
    doc.addEventListener("focusin", (event) => {
      const element = event.target as Element;
      if (element.matches(".vditor-sv, .vditor-ir [contenteditable=true]"))
        hasCaret.current = true;
    });
    const [base, content, code] = theme();
    // Strip preview-only media and event attributes without touching source Markdown.
    function previewHtml(html: string) {
      const template = doc!.createElement("template");
      template.innerHTML = html;
      template.content
        .querySelectorAll(
          "img,style,link,script,iframe,meta,form,audio,video,object,embed",
        )
        .forEach((el) => el.remove());
      for (const node of template.content.querySelectorAll("*")) {
        for (const attr of node.getAttributeNames()) {
          if (/^on/i.test(attr)) node.removeAttribute(attr);
        }
      }
      return template.innerHTML;
    }
    const instance = new win.Vditor("writer", {
      cdn: "/vditor",
      mode: editableMode.current,
      height: "100%",
      lang: locale === "zh" ? "zh_CN" : "en_US",
      value: latest.current.value,
      theme: base,
      cache: { enable: false },
      undoDelay: 16,
      placeholder: tr(
        "直接写正文，支持 Markdown、公式和表格…",
        "Write in Markdown with equations and tables…",
      ),
      toolbar: [
        "headings",
        "bold",
        "italic",
        "list",
        "quote",
        "link",
        "code",
        "table",
        "undo",
        "redo",
        "edit-mode",
      ],
      image: { isPreview: false },
      link: { isOpen: false },
      preview: {
        actions: [],
        delay: 160,
        transform: previewHtml,
        mode: "both",
        theme: { current: content },
        hljs: {
          style: code,
          // Replace Vditor's inline handlers before inserting the code menu.
          renderMenu(_block, menu) {
            const icon = menu.querySelector("span");
            const text = menu.querySelector("textarea")?.value;
            if (!icon || text === undefined) return;
            icon.removeAttribute("onmouseover");
            icon.removeAttribute("onclick");
            icon.tabIndex = 0;
            icon.setAttribute("role", "button");
            const label = tr("复制代码", "Copy code");
            icon.setAttribute("aria-label", label);
            icon.addEventListener("click", async (e) => {
              e.preventDefault();
              e.stopPropagation();
              try {
                await navigator.clipboard.writeText(text);
                icon.setAttribute("aria-label", tr("已复制", "Copied"));
              } catch {
                icon.setAttribute(
                  "aria-label",
                  tr("请选中代码复制", "Select code to copy"),
                );
              }
              setTimeout(() => icon.setAttribute("aria-label", label), 1800);
            });
            icon.addEventListener("keydown", (e) => {
              if (e.key === "Enter" || e.key === " ") {
                e.preventDefault();
                icon.click();
              }
            });
          },
        },
        markdown: { sanitize: true },
        math: { engine: "KaTeX" },
        render: { media: { enable: false } },
      },
      input: publish,
      after: () => {
        if (!active()) return;
        editor.current = instance;
        if (last.current !== latest.current.value)
          instance.setValue(latest.current.value, true);
        last.current = latest.current.value;
        setStatus("ready");
      },
    });
  }

  function switchMode(next: Mode) {
    if (next === mode) return;
    const doc = iframe.current?.contentDocument;
    if (
      next !== "preview" &&
      doc &&
      editor.current &&
      next !== editor.current.getCurrentMode()
    ) {
      // The native menu updates selection, history and both rendering surfaces.
      const action = doc.querySelector<HTMLButtonElement>(
        'button[data-mode="' + next + '"]',
      );
      if (navigator.userAgent.includes("iPhone"))
        action?.dispatchEvent(new Event("touchstart"));
      else action?.click();
      editableMode.current = next;
      hasCaret.current = false;
    }
    setMode(next);
  }

  const preview = mode === "preview";
  const modes = [
    ["ir", PencilLine, tr("即时渲染", "Instant")],
    ["sv", Columns2, tr("分屏预览", "Split view")],
    ["preview", Eye, tr("纯预览", "Preview")],
  ] as const;
  return (
    <div className="pl-vditor">
      <div className="pl-editor-modes">
        <div role="group" aria-label={tr("编辑模式", "Editor mode")}>
          {modes.map(([value, Icon, label]) => (
            <button
              key={value}
              type="button"
              disabled={status !== "ready" && value === "sv"}
              aria-pressed={mode === value}
              onClick={() => switchMode(value)}
            >
              <Icon size={16} />
              {label}
            </button>
          ))}
        </div>
        {props.tools && (
          <div className="pl-editor-tools-slot">{props.tools}</div>
        )}
      </div>
      <div className="pl-editor-canvas" data-preview={preview}>
        {status === "error" ? (
          <textarea
            aria-label="Markdown"
            value={props.value}
            onChange={(e) => props.onChange(e.target.value)}
            inert={preview}
          />
        ) : (
          <iframe
            key={locale}
            ref={iframe}
            inert={preview}
            sandbox="allow-scripts allow-same-origin"
            srcDoc={frame}
            title={tr("Markdown 编辑器", "Markdown editor")}
            onLoad={(e) => mount(e.currentTarget)}
          />
        )}
        {preview && (
          <article
            className="pl-pure-preview"
            tabIndex={0}
            aria-label={tr("正文预览", "Manuscript preview")}
          >
            {props.value.trim() ? (
              <CardMarkdown text={props.value} />
            ) : (
              <p>{tr("暂无正文", "No text yet")}</p>
            )}
          </article>
        )}
      </div>
    </div>
  );
}
