// The bar across the top of every page while practising (D-198): which role, that the data is
// made up and nothing is saved, and the way out. It loads only in practice (PracticeBarSlot.tsx, install.ts).
import { Icon } from "../../components/Icon";
import { endPractice, practiceRole } from "./mode";
import { PRACTICE_LABELS } from "./roles";

export function PracticeBar() {
  const role = practiceRole();
  if (!role) return null;
  return (
    <div className="view-as practice-bar" role="status">
      <Icon name="info" size={16} />
      <span>
        <strong>Practice</strong> as {PRACTICE_LABELS[role]}: sample data, nothing is saved or sent.
      </span>
      <button type="button" className="view-as__stop" onClick={() => endPractice()}>
        Exit practice
      </button>
    </div>
  );
}
