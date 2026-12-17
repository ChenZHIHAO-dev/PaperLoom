import { useCallback, useEffect, useState } from "react";
import { ExternalLink, ImageOff, ZoomIn } from "lucide-react";
import { Dialog } from "./Dialog";
import { usePreferences } from "../features/settings/preferences";
import type { VisionImage, VisualManifest } from "./types";
import "./vision-images.css";

function assetUrl(image: VisionImage) {
  return /^\/api\/v1\/vision\/assets\/[a-zA-Z0-9_-]+$/.test(image.url) ? image.url : null;
}
function sourceUrl(value: string | undefined) {
  try {
    const url = new URL(value ?? "");
    return ["http:", "https:"].includes(url.protocol) && !url.username && !url.password ? url.href : null;
  } catch { return null; }
}
function ImageTile({ image, onOpen }: { image: VisionImage; onOpen: (image: VisionImage) => void }) {
  const { tr } = usePreferences();
  const [failed, setFailed] = useState(false);
  const url = assetUrl(image);
  const label = image.page ? tr(`第 ${image.page} 页`, `Page ${image.page}`) : image.filename || tr("图片", "Image");
  return <button className="vision-image-tile" type="button" onClick={() => onOpen(image)} aria-label={tr(`放大图片：${label}`, `Enlarge image: ${label}`)}>
    {url && !failed ? <img src={url} alt={label} loading="lazy" onError={() => setFailed(true)} /> : <span className="vision-image-unavailable"><ImageOff size={22} /><span>{tr("图片无法载入", "Image unavailable")}</span></span>}
    <span className="vision-image-caption"><span>{label}</span><ZoomIn size={15} aria-hidden="true" /></span>
  </button>;
}

/** Owner-authenticated assets only; this display primitive never fetches models or changes state. */
export function VisionImages({ images, label }: { images: VisionImage[]; label?: string }) {
  const { tr } = usePreferences();
  const [opened, setOpened] = useState<VisionImage | null>(null);
  const [failed, setFailed] = useState(false);
  const close = useCallback(() => setOpened(null), []);
  useEffect(() => { if (opened && !images.some((image) => image.id === opened.id)) setOpened(null); }, [images, opened]);
  if (!images.length) return null;
  const source = sourceUrl(opened?.source_url);
  const title = opened?.page ? tr(`论文第 ${opened.page} 页`, `Paper page ${opened.page}`) : opened?.filename || tr("图片预览", "Image preview");
  const url = opened && assetUrl(opened);
  return <>
    <div className="vision-images" aria-label={label ?? tr("图片", "Images")}>{images.map((image) => <ImageTile key={image.id} image={image} onOpen={(value) => { setOpened(value); setFailed(false); }} />)}</div>
    {opened && <Dialog label={tr("图片预览", "Image preview")} onClose={close} className="vision-image-dialog">
      <header><h2>{title}</h2><p>{opened.width} × {opened.height}{source && <a href={source} target="_blank" rel="noreferrer">{tr("查看来源", "View source")}<ExternalLink size={14} /></a>}</p></header>
      <div className="vision-image-large">{url && !failed ? <img src={url} alt={title} onError={() => setFailed(true)} /> : <p role="status">{tr("图片无法载入，请稍后重新打开。", "The image could not load. Try opening it again later.")}</p>}</div>
    </Dialog>}
  </>;
}

export function VisualCoverage({ manifest, legacy = false, context = false }: { manifest: VisualManifest | null | undefined; legacy?: boolean; context?: boolean }) {
  const { tr } = usePreferences();
  if (!manifest) return legacy ? <p className="vision-coverage-note">{context ? tr("当前上下文未记录论文页图像。", "No paper page images are recorded for this context.") : tr("本次未记录自动论文页图像输入。", "No automatic paper page image input is recorded for this result.")}</p> : null;
  const images = manifest.images ?? [];
  const selected = [...new Set(images.flatMap((image) => Number.isInteger(image.page) && image.page! > 0 ? [image.page!] : []))];
  const omitted = manifest.omitted_pages ?? [];
  const failed = manifest.failed_pages ?? [];
  const reasonLabels: Record<string, [string, string]> = {
    renderer_unavailable: ["页图像渲染服务不可用。", "The page-image renderer is unavailable."],
    pdf_unreadable: ["PDF 无法读取。", "The PDF could not be read."],
    too_many_pages: ["PDF 页数超过处理上限。", "The PDF exceeds the page-processing limit."],
    pdf_render_timeout: ["PDF 图像准备超时。", "PDF image preparation timed out."],
    pdf_render_failed: ["PDF 图像准备失败。", "PDF image preparation failed."],
    pdf_output_too_large: ["渲染图像超过大小上限。", "Rendered images exceed the size limit."],
    page_render_failed: ["部分页图像准备失败。", "Some page images could not be prepared."],
    page_limit: ["页图像数量达到本次上限。", "The page-image limit was reached."],
    no_figure_candidates: ["未定位到可用的图表页。", "No usable figure pages were located."],
    image_storage_unavailable: ["图像暂时无法保存。", "The images could not be saved."],
  };
  const summary = images.length
    ? context ? tr(`上下文页图像：${images.length} 张`, `Context page images: ${images.length}`) : tr(`论文图像输入：${images.length} 张页图像`, `Paper image input: ${images.length} page image${images.length === 1 ? "" : "s"}`)
    : manifest.status === "disabled" ? tr("论文图像输入：已关闭", "Paper image input: disabled")
    : tr("论文图像输入：未取得图像", "Paper image input: no images obtained");
  return <details className="vision-coverage" data-visual-status={manifest.status}>
    <summary>{summary}{(omitted.length > 0 || failed.length > 0 || manifest.status === "partial") && <span>{tr("部分覆盖", "Partial coverage")}</span>}</summary>
    <div className="vision-coverage-body">
      {selected.length > 0 && <p>{tr("已提供页码", "Supplied pages")}：{selected.join(", ")}{manifest.total_pages != null && <span> / {tr(`全文 ${manifest.total_pages} 页`, `${manifest.total_pages} pages total`)}</span>}</p>}
      {omitted.length > 0 && <p>{tr("未提供的候选页码", "Omitted candidate pages")}：{omitted.join(", ")}</p>}
      {failed.length > 0 && <p>{tr("图像准备失败页码", "Image preparation failed on pages")}：{failed.join(", ")}</p>}
      {manifest.status === "disabled" && <p>{tr("本次未启用自动论文图表。", "Automatic paper figures were disabled for this input.")}</p>}
      {manifest.status === "unavailable" && <p>{tr("论文图像未能取得，本次仍以可用文字为依据。", "Paper images could not be obtained; this input uses the available text.")}</p>}
      {manifest.reason && <p>{reasonLabels[manifest.reason] ? tr(...reasonLabels[manifest.reason]) : tr("部分论文图像未能纳入，具体覆盖以以上记录为准。", "Some paper images were not included; the coverage recorded above applies.")}</p>}
      {images.length > 0 && <p>{tr("仅以上已提供页码属于本次视觉范围，其余页未提供图像。", "Only the supplied pages above are within this visual input; other pages have no images supplied.")}</p>}
      <VisionImages images={images} label={tr("论文页图像", "Paper page images")} />
    </div>
  </details>;
}
