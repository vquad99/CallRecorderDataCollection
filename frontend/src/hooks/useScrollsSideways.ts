// A box that scrolls sideways (a wide table or code on a narrow screen) must be reachable with the
// keyboard, or its hidden part cannot be read without a mouse (WCAG 2.1.1; axe
// "scrollable-region-focusable", UI audit 2026-12-15). Only while it scrolls: a box that fits
// adds no stop to the Tab order. A named group, not a region: a page with several such boxes
// would otherwise hold landmarks of the same name.
import { useEffect, useState, type HTMLAttributes, type RefObject } from "react";

/** Tab stop, role and name for the box while its content is wider than it; nothing otherwise. */
export function useScrollsSideways(
  box: RefObject<HTMLElement | null>,
  name: string,
): HTMLAttributes<HTMLElement> {
  const [scrolls, setScrolls] = useState(false);
  useEffect(() => {
    const el = box.current;
    // Tests (jsdom) have no ResizeObserver, and lay nothing out: nothing scrolls there.
    if (!el || typeof ResizeObserver === "undefined") return undefined;
    // It reports each box it watches once at the start, then whenever its size changes: the
    // box, and its content, which grows too (rows arrive after the frame is drawn).
    const observer = new ResizeObserver(() => setScrolls(el.scrollWidth > el.clientWidth + 1));
    for (const part of [el, ...el.children]) observer.observe(part);
    return () => observer.disconnect();
  }, [box]);
  return scrolls ? { tabIndex: 0, role: "group", "aria-label": `${name}, scrolls sideways` } : {};
}
