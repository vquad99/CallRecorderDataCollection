// The camera and microphone check for everyone who signs in (D-180): in the menu for every role.
import { PageHeader } from "../../components/PageHeader";
import { DeviceCheck } from "./DeviceCheck";

export function DeviceCheckPage() {
  return (
    <section aria-labelledby="devcheck-title" className="stack">
      <PageHeader
        id="devcheck-title"
        title="Camera and microphone"
        lead="Check that this browser may use them, and that they work. Nothing is recorded or sent."
      />
      <DeviceCheck />
    </section>
  );
}
