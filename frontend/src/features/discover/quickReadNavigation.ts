export type Direction = -1 | 1;

export function paperStep(
  page: number,
  index: number,
  direction: Direction,
  pageSize: number,
  total: number,
) {
  const offset = (page - 1) * pageSize + index + direction;
  if (offset < 0 || offset >= total) return null;
  return { page: Math.floor(offset / pageSize) + 1, index: offset % pageSize };
}

// A fresh gesture must start at the edge. Reaching it while reading a
// long abstract, selecting text or panning sideways never turns the page.
export function swipeStep(
  dx: number,
  dy: number,
  duration: number,
  startedAtTop: boolean,
  startedAtBottom: boolean,
): Direction | null {
  if (duration > 750 || Math.abs(dy) < 64 || Math.abs(dy) < Math.abs(dx) * 1.6)
    return null;
  if (dy < 0 && startedAtBottom) return 1;
  if (dy > 0 && startedAtTop) return -1;
  return null;
}
