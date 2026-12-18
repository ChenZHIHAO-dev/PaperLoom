export type ReaderKind = "cloud" | "local";

export interface ReaderTarget {
  kind: ReaderKind;
  id: string;
}

export interface ReaderPosition {
  page: number;
  offset: number;
  annotationId?: string;
}

export interface ReaderRect {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ReaderSelection {
  page: number;
  quote: string;
  rects: ReaderRect[];
  start?: number | null;
  end?: number | null;
}

export interface ReaderAnnotation extends ReaderSelection {
  id: string;
  note: string;
  created_at: string;
}

export interface ReaderBlock {
  id: string;
  text: string;
  heading?: string;
  url?: string;
}

export interface ReaderDocument {
  format: "pdf" | "html" | "abstract" | "excerpt" | "unavailable";
  version: string | null;
  pdf_url?: string;
  download_name?: string;
  page_count?: number | null;
  source_url?: string;
  blocks?: ReaderBlock[];
  text?: string;
  reason?: string | null;
}

export interface ReaderSnapshot extends ReaderTarget {
  title: string;
  title_zh?: string;
  source_url: string;
  linked_pdf: { id: string; title: string } | null;
  can_prepare: boolean;
  document: ReaderDocument;
  progress: ReaderPosition | null;
  is_read: boolean;
  note: string;
  annotations: ReaderAnnotation[];
}

export interface ReaderSurfaceActions {
  initialPosition: ReaderPosition | null;
  annotations: ReaderAnnotation[];
  onPosition: (position: ReaderPosition) => void;
  onSelection: (selection: ReaderSelection | null) => void;
  onNavigateReady: (navigate: ((position: ReaderPosition) => void) | null) => void;
}
