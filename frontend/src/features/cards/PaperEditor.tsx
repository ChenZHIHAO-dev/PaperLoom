import { useEffect, useRef, useState } from "react";
import type Vditor from "vditor";
import { Columns2, PencilLine } from "lucide-react";
import { usePreferences } from "../settings/preferences";
import "./paper-editor.css";

type Props = {
  value: string;
  onChange: (markdown: string) => void;
  onImages: (files: File[]) => void;
  onMarkdownFile?: (file: File) => void;
};

// Vditor installs global styles, keyboard listeners and plug-ins. Keep these in a
// separate document and block network media, inline scripts, frames and forms.
// The document is constant: manuscript text enters only via Vditor.setValue.
const frame = `<!doctype html><html><head>
<meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; base-uri 'none'; form-action 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src data: blob:; font-src 'self' data:">
<link rel="stylesheet" href="/vditor/dist/index.css">
<style>
html,body,#writer {margin:0;height:100%;box-sizing:border-box}
#writer {border:0;border-radius:0;font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif}
#writer .vditor-toolbar {padding:4px 8px!important;flex-wrap:wrap}
#writer .vditor-toolbar__item {padding:0 2px}
#writer .vditor-toolbar__item>button {width:34px;height:36px}
#writer .vditor-reset {font-family:system-ui,"PingFang SC","Microsoft YaHei",sans-serif;line-height:1.8;padding:16px!important;overflow-wrap:anywhere}
#writer textarea.vditor-sv {font-family:ui-monospace,Consolas,monospace;line-height:1.65}
#writer .vditor-preview {min-width:0}
#writer .vditor-preview .vditor-reset {padding:16px!important}
#writer img,#writer [data-type=html-block] .vditor-ir__preview, #writer .vditor-toolbar__item:has([data-type=edit-mode]) {display:none}
@media(max-width:540px) {
 #writer .vditor-toolbar__item>button {width:40px;height:44px}
 #writer .vditor-reset {padding:10px!important}
 #writer .vditor-preview .vditor-reset {padding:10px!important}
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
  const [mode, setMode] = useState<"ir" | "sv">("ir");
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
    }
  }, [props.value]);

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
      mode,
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

  function switchMode(next: "ir" | "sv") {
    const doc = iframe.current?.contentDocument;
    if (!editor.current || !doc || next === mode) return;
    // Vditor exposes mode switching via its menu, including touchstart on iOS.
    const action = doc.querySelector<HTMLButtonElement>(
      'button[data-mode="' + next + '"]',
    );
    if (navigator.userAgent.includes("iPhone"))
      action?.dispatchEvent(new Event("touchstart"));
    else action?.click();
    setMode(next);
  }

  return (
    <div className="pl-vditor">
      <div className="pl-editor-modes">
        <strong>Markdown</strong>
        <button
          type="button"
          disabled={status !== "ready"}
          aria-pressed={mode === "ir"}
          onClick={() => switchMode("ir")}
        >
          <PencilLine size={16} />
          {tr("即时渲染", "Instant")}
        </button>
        <button
          type="button"
          disabled={status !== "ready"}
          aria-pressed={mode === "sv"}
          onClick={() => switchMode("sv")}
        >
          <Columns2 size={16} />
          {tr("分屏预览", "Split view")}
        </button>
      </div>
      {status === "error" ? (
        <textarea
          aria-label="Markdown"
          value={props.value}
          onChange={(e) => props.onChange(e.target.value)}
        />
      ) : (
        <iframe
          key={locale}
          ref={iframe}
          sandbox="allow-scripts allow-same-origin"
          srcDoc={frame}
          title={tr("Markdown 编辑器", "Markdown editor")}
          onLoad={(e) => mount(e.currentTarget)}
        />
      )}
    </div>
  );
}
