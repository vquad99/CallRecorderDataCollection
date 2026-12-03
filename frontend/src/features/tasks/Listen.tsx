// Listening to a recording on the task page: a Listen button that fetches a short-lived link, and
// the newest finished recording of a task (D-092).
import { useState } from "react";

import * as rec from "../../api/recordings";
import { Button } from "../../components/form/Button";
import { ErrorNotice } from "../../components/Notice";
import { useAction } from "../../hooks/useAction";
import { useResource } from "../../hooks/useResource";

export function Player({ assetId, label = "Recording" }: { assetId: string; label?: string }) {
  const [src, setSrc] = useState<string | null>(null);
  // The browser could not play it (a link that expired, a broken file): say so, offer Listen again.
  const [failed, setFailed] = useState(false);
  const { busy, error, run } = useAction();
  if (src) {
    return (
      // Speech recordings carry no captions.
      // eslint-disable-next-line jsx-a11y/media-has-caption
      <audio
        controls
        src={src}
        className="player"
        aria-label={label}
        onError={() => {
          setSrc(null);
          setFailed(true);
        }}
      />
    );
  }
  return (
    <div>
      {failed ? (
        <p className="notice notice--error" role="alert">
          The recording could not be played. Click Listen to try again.
        </p>
      ) : null}
      <Button
        variant="secondary"
        icon="play"
        busy={busy !== null}
        onClick={() =>
          void run(async () => {
            setFailed(false);
            setSrc((await rec.assetUrl(assetId, "play")).url);
          })
        }
      >
        Listen
      </Button>
      <ErrorNotice error={error} />
    </div>
  );
}

/** The delivery file of the task's current recording (its newest finished one), to listen to. */
export function ListenLatest({ taskId }: { taskId: string }) {
  const { state } = useResource(() => rec.listRecordings(taskId), [taskId]);
  // Not loaded: say why, rather than show no Listen button at all.
  if (state.status === "failed") return <ErrorNotice error={state.error} />;
  if (state.status !== "loaded") return null;
  const latest = state.data.find((r) => r.current);
  const asset = latest ? rec.deliveryAsset(latest.assets) : undefined;
  return asset ? (
    <Player assetId={asset.id} />
  ) : (
    <p className="muted">No finished recording yet.</p>
  );
}
