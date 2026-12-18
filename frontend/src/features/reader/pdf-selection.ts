import type {
  ReaderAnnotation,
  ReaderPosition,
  ReaderRect,
  ReaderSelection,
} from "./types";

// PDF.js page dimensions follow the displayed rotation, so normalized boxes
// align with the same PDF version at any zoom or device size.
function normalizedRect(rect: DOMRect, page: DOMRect): ReaderRect | null {
  const left = Math.max(rect.left, page.left);
  const top = Math.max(rect.top, page.top);
  const right = Math.min(rect.right, page.right);
  const bottom = Math.min(rect.bottom, page.bottom);
  if (right - left < 1 || bottom - top < 1) return null;
  return {
    x: (left - page.left) / page.width,
    y: (top - page.top) / page.height,
    width: (right - left) / page.width,
    height: (bottom - top) / page.height,
  };
}

function pageFor(node: Node) {
  const element = node instanceof Element ? node : node.parentElement;
  return element
    ?.closest(".textLayer")
    ?.closest<HTMLElement>(".page[data-page-number]");
}

export function selectedPdfText(viewport: HTMLElement, selection: Selection) {
  if (!selection.rangeCount || selection.isCollapsed) return null;
  const range = selection.getRangeAt(0);
  const page = pageFor(range.startContainer);
  if (!page || !viewport.contains(page)) return null;
  if (page !== pageFor(range.endContainer)) return { issue: "page" } as const;
  const quote = selection.toString().trim();
  if (!quote) return null;
  const pageBounds = page.getBoundingClientRect();
  const rects = Array.from(range.getClientRects())
    .map((rect) => normalizedRect(rect, pageBounds))
    .filter((rect): rect is ReaderRect => rect !== null);
  if (!rects.length) return null;
  if (quote.length > 3000 || rects.length > 100)
    return { issue: "length" } as const;
  const result: ReaderSelection = {
    page: Number(page.dataset.pageNumber),
    quote,
    rects,
  };
  return { selection: result } as const;
}

export function placePdfAnnotations(
  page: HTMLElement,
  annotations: ReaderAnnotation[],
) {
  const previous = page.querySelector(":scope > .reader-pdf-annotations");
  if (!annotations.length) {
    previous?.remove();
    return;
  }
  const layer = previous ?? document.createElement("div");
  layer.className = "reader-pdf-annotations";
  layer.setAttribute("aria-hidden", "true");
  const marks = [];
  for (const annotation of annotations) {
    for (const rect of annotation.rects) {
      const mark = document.createElement("span");
      mark.style.left = `${rect.x * 100}%`;
      mark.style.top = `${rect.y * 100}%`;
      mark.style.width = `${rect.width * 100}%`;
      mark.style.height = `${rect.height * 100}%`;
      mark.dataset.annotationId = annotation.id;
      marks.push(mark);
    }
  }
  layer.replaceChildren(...marks);
  if (!previous) page.append(layer);
}

export function pdfPagePosition(
  viewport: HTMLElement,
  element: HTMLElement,
  page: number,
): ReaderPosition {
  const bounds = element.getBoundingClientRect();
  const ratio = bounds.height
    ? (viewport.getBoundingClientRect().top - bounds.top) / bounds.height
    : 0;
  const offset = Math.round(Math.max(0, Math.min(1, ratio)) * 1000) / 1000;
  return { page, offset };
}
