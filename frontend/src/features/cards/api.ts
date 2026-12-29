import { api, ApiError } from "../../shared/api";

export type Card = {
  id: string;
  paper_id: string;
  title_zh: string;
  title_en: string;
  venue: string;
  year: number | null;
  tags: string[];
  url: string;
  markdown?: string;
  motivation: string;
  method: string;
  results: string;
  status: "published" | "draft" | "archived";
  images: string[];
  can_edit: boolean;
  saved: boolean;
};

export type Candidate = Omit<Card, "status"> & { status: "candidate" };
export type CardPage<T = Card> = { items: T[]; total: number };
export const getCard = (id: string, signal?: AbortSignal) =>
  api<Card>("/cards/" + encodeURIComponent(id), { signal });
export const tagSettings = (tags?: string[]) =>
  api<{ tags: string[] }>(
    "/cards/preferences",
    tags ? { method: "PUT", body: JSON.stringify({ tags }) } : {},
  );

function readImage(file: File) {
  return new Promise<string>((resolve, reject) => {
    const reader = new FileReader();
    reader.onerror = reader.onabort = () =>
      reject(new ApiError(400, "Image unavailable", "invalid_card_image"));
    reader.onload = () => resolve(String(reader.result));
    reader.readAsDataURL(file);
  });
}

export async function saveCard(
  id: string | undefined,
  data: Partial<Card> & { keep_images: string[]; image_order: string[] },
  files: File[],
) {
  const {
    paper_id,
    title_zh,
    title_en,
    venue,
    year,
    tags,
    url,
    motivation,
    method,
    results,
    status,
    keep_images,
  } = data;
  const images = await Promise.all(files.map(readImage));
  return api<Card>(id ? "/cards/" + encodeURIComponent(id) : "/cards", {
    method: id ? "PUT" : "POST",
    body: JSON.stringify({
      paper_id: paper_id || null,
      title_zh,
      title_en,
      venue,
      year,
      tags,
      url,
      markdown: data.markdown,
      image_order: data.image_order,
      motivation,
      method,
      results,
      status,
      keep_images,
      images,
    }),
  });
}

export type AssistAction = "draft" | "summary" | "format";
export function assistCard(input: {
  action?: AssistAction;
  markdown: string;
  url: string;
  title_zh: string;
  title_en: string;
}) {
  const request_id =
    crypto.randomUUID?.() ??
    Array.from(crypto.getRandomValues(new Uint8Array(16)), (x) =>
      x.toString(16).padStart(2, "0"),
    ).join("");
  return api<Partial<Card>>("/cards/assist", {
    method: "POST",
    body: JSON.stringify({ ...input, request_id }),
  });
}
