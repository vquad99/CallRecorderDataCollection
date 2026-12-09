// Where the practice bar goes on every page (D-198). Outside practice it is nothing; in practice
// the bar comes with the practice answers (install.ts), already loaded before the first screen.
import { lazy, Suspense } from "react";

import { practiceRole } from "./mode";

const PracticeBar = lazy(() => import("./install").then((m) => ({ default: m.PracticeBar })));

export function PracticeBarSlot() {
  if (!practiceRole()) return null;
  return (
    <Suspense fallback={null}>
      <PracticeBar />
    </Suspense>
  );
}
