// Data that changes on the server by itself (a phone call, an export being prepared): loaded like
// any page data, then fetched again quietly every few seconds while `keepGoing` says it is still
// changing. What is on screen stays until the newer answer replaces it, and an older answer that
// arrives late never replaces a newer one. A hidden tab does not ask (it asks at once when shown
// again), and these requests do not count as the person's use of the site (D-141).
import { useCallback, useEffect, useRef } from "react";

import { inBackground } from "../api/client";
import { useResource } from "./useResource";

export function usePolling<T>(
  load: () => Promise<T>,
  deps: readonly unknown[],
  // How often to ask; it can depend on what is on screen, so a slow change is not asked about as
  // often as a quick one (D-163).
  everyMs: number | ((data: T) => number),
  keepGoing: (data: T) => boolean,
) {
  const { state, reload, replace } = useResource(load, deps);
  const latestLoad = useRef(load);
  useEffect(() => {
    latestLoad.current = load;
  });
  const newest = useRef(0);
  const refresh = useCallback(() => {
    const mine = ++newest.current;
    return inBackground(latestLoad.current)
      .then((data) => {
        if (mine === newest.current) replace(data);
      })
      .catch(() => undefined);
  }, [replace]);
  const moving = state.status === "loaded" && keepGoing(state.data);
  // A number, so a new function on each render does not restart the timer.
  const interval =
    state.status === "loaded" && typeof everyMs === "function" ? everyMs(state.data) : everyMs;
  useEffect(() => {
    if (!moving || typeof interval !== "number") return;
    const timer = window.setInterval(() => {
      if (!document.hidden) void refresh();
    }, interval);
    const shown = () => {
      if (!document.hidden) void refresh();
    };
    document.addEventListener("visibilitychange", shown);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", shown);
    };
  }, [moving, refresh, interval]);
  return { state, reload, replace, refresh };
}
