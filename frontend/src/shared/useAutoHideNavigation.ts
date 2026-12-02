import { useEffect, useRef, useState } from "react";

interface ScrollPosition {
  position: number;
  travel: number;
  direction: number;
}

/** One scroll policy for every route and nested vertical reader. */
export function useAutoHideNavigation(pageKey: string) {
  const [hidden, setHidden] = useState(false);
  const navRef = useRef<HTMLElement>(null);
  useEffect(() => {
    setHidden(false);
    const positions = new WeakMap<EventTarget, ScrollPosition>();
    positions.set(document, {
      position: window.scrollY,
      travel: 0,
      direction: 0,
    });
    let frame = 0;
    let pending: EventTarget | null = null;
    const reveal = () => setHidden(false);
    const inspect = () => {
      frame = 0;
      const target = pending;
      pending = null;
      if (!target) return;
      const isPage =
        target === document ||
        target === window ||
        target === document.documentElement ||
        target === document.body;
      if (
        !isPage &&
        (!(target instanceof HTMLElement) ||
          target.scrollHeight <= target.clientHeight + 1)
      )
        return;
      const container = isPage ? document : target;
      const raw = isPage ? window.scrollY : (target as HTMLElement).scrollTop;
      const position = Math.max(0, raw);
      const previous = positions.get(container) || {
        position: 0,
        travel: 0,
        direction: 0,
      };
      const delta = position - previous.position;
      if (position <= 16) {
        positions.set(container, { position, travel: 0, direction: 0 });
        reveal();
        return;
      }
      if (Math.abs(delta) < 1) return;
      const direction = delta > 0 ? 1 : -1;
      const travel =
        direction === previous.direction
          ? previous.travel + Math.abs(delta)
          : Math.abs(delta);
      positions.set(container, { position, travel, direction });
      if (
        navRef.current?.contains(document.activeElement) &&
        document.activeElement instanceof HTMLElement &&
        document.activeElement.matches(":focus-visible")
      ) {
        reveal();
        return;
      }
      if (direction < 0 && travel >= 10) reveal();
      else if (direction > 0 && position > 80 && travel >= 18) setHidden(true);
    };
    const scroll = (event: Event) => {
      pending = event.target;
      if (!frame) frame = requestAnimationFrame(inspect);
    };
    const focus = (event: FocusEvent) => {
      if (
        event.target instanceof Node &&
        navRef.current?.contains(event.target)
      )
        reveal();
    };
    const key = (event: KeyboardEvent) => {
      if (event.key === "Tab") reveal();
    };
    // Scroll does not bubble; capture observes document and dialog/reader scrolls.
    document.addEventListener("scroll", scroll, {
      capture: true,
      passive: true,
    });
    document.addEventListener("focusin", focus);
    document.addEventListener("keydown", key);
    return () => {
      document.removeEventListener("scroll", scroll, true);
      document.removeEventListener("focusin", focus);
      document.removeEventListener("keydown", key);
      if (frame) cancelAnimationFrame(frame);
    };
  }, [pageKey]);
  return { hidden, navRef };
}
