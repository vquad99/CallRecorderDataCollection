// The Practice page (D-198): pick a role and use its real screens on a sample project, with
// nothing saved. Admins may practise any role; others their own, and the participant's page.
import { useSearchParams } from "react-router";

import { useAuth } from "../../auth/AuthContext";
import { Button } from "../../components/form/Button";
import { Icon, type IconName } from "../../components/Icon";
import { PageHeader } from "../../components/PageHeader";
import { endPractice, practiceRole, type PracticeRole } from "./mode";
import { PRACTICE_LABELS, practiceRolesFor, startPractice } from "./roles";
import "./practice.css";

const WHAT: Record<PracticeRole, { icon: IconName; text: string; tries: string[] }> = {
  MODERATOR: {
    icon: "mic",
    text: "Your task list and task pages, as a moderator sees them.",
    tries: [
      "Photograph the signed consent form (2 pages) and the address proof",
      "Start the session and record face to face with your microphone",
      "Make a pretend phone call: A answers, call B, record, close",
      "Fill the device details and send the recording to QC",
      "Fix a consent form QC sent back",
      "Add a participant and make a task",
    ],
  },
  QC_EXECUTIVE: {
    icon: "verified",
    text: "Recordings waiting for your check, as a QC Executive sees them.",
    tries: [
      "Listen to a recording and read the automatic check",
      "Answer the QC checklist and check both consent forms",
      "Pass, reject with a reason, or send back for a consent form",
    ],
  },
  SQC: {
    icon: "ok",
    text: "Recordings QC passed and picked for your check, as the SQC sees them.",
    tries: ["Listen and read QC's answers", "Approve, or reject with a reason"],
  },
  PARTICIPANT: {
    icon: "user",
    text: "The private page a participant opens from their link.",
    tries: [
      "See their consent, sessions and minutes",
      "Check the camera and microphone before a session",
    ],
  },
};

export function PracticePage() {
  const { user } = useAuth();
  const [params] = useSearchParams();
  const practising = practiceRole();
  const roles = practiceRolesFor(user?.roles ?? []);
  const asked = params.get("role");

  if (practising) {
    return (
      <section aria-labelledby="practice-title" className="stack">
        <PageHeader
          id="practice-title"
          title="Practice"
          lead="Nothing you do in practice is saved."
        />
        <section className="card stack stack--tight">
          <p>
            You are practising as <strong>{PRACTICE_LABELS[practising]}</strong>. Nothing you do
            here is saved.
          </p>
          <div className="actions">
            <Button icon="logout" onClick={() => endPractice()}>
              Exit practice
            </Button>
          </div>
        </section>
      </section>
    );
  }

  return (
    <section aria-labelledby="practice-title" className="stack">
      <PageHeader
        id="practice-title"
        title="Practice"
        lead="Try the platform as a role, on a sample project. Nothing you do here is saved."
      />
      <section className="card practice-how" aria-labelledby="practice-how">
        <h2 id="practice-how">How practice works</h2>
        <ul className="practice-how__list">
          <li>
            <Icon name="ok" size={16} /> The same screens and buttons as the real work, with sample
            people, tasks and recordings.
          </li>
          <li>
            <Icon name="lock" size={16} /> Nothing is saved or sent: no real data is read or
            changed, no phone rings, no email goes out.
          </li>
          <li>
            <Icon name="refresh" size={16} /> Reloading the page starts the practice again from the
            start. A bar at the top shows you are practising; <strong>Exit practice</strong> brings
            you back.
          </li>
        </ul>
      </section>
      <div className="practice-roles">
        {roles.map((role) => (
          <section
            key={role}
            className={
              role === asked ? "card practice-role practice-role--asked" : "card practice-role"
            }
            aria-labelledby={`practice-${role}`}
          >
            <h2 id={`practice-${role}`} className="practice-role__title">
              <Icon name={WHAT[role].icon} size={20} /> {PRACTICE_LABELS[role]}
            </h2>
            <p className="muted">{WHAT[role].text}</p>
            <ul className="practice-role__tries">
              {WHAT[role].tries.map((t) => (
                <li key={t}>{t}</li>
              ))}
            </ul>
            <div className="actions">
              <Button icon="play" onClick={() => startPractice(role)}>
                Practise as {PRACTICE_LABELS[role]}
              </Button>
            </div>
          </section>
        ))}
      </div>
    </section>
  );
}
