// The moderator's phone line in practice mode (D-198): it shows and behaves as the real line does
// (Ready, On a call, Ready again after the call; features/phoneline/line.ts), but connects to
// nothing.
import type { PhoneLine } from "../phoneline/PhoneLine";

export function startPracticeLine(show: (line: PhoneLine | null) => void): () => void {
  let call: string | null = null;
  const publish = () =>
    show({
      status: call ? "busy" : "ready",
      words: call ? "Phone line: On a call" : "Phone line: Ready",
      call,
      onCall,
      retry: publish,
    });
  const onCall = (next: string | null) => {
    if (next === call) return;
    call = next;
    publish();
  };
  publish();
  return () => show(null);
}
