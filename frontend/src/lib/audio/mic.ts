/**
 * Microphone: getUserMedia with the browser's echo cancellation (the server
 * relies on it, EC-M-07) -> capture worklet -> 20 ms PCM16 frames.
 * Survives a device change by re-attaching to the new default device (EC-M-08).
 */
import workletUrl from "./capture.worklet.ts?worker&url";

export interface Mic {
  setMuted(muted: boolean): void;
  stop(): void;
}

export interface MicOptions {
  audioContext: AudioContext;
  onFrame: (frame: ArrayBuffer) => void;
  onLevel?: (rms: number) => void;
  onLost?: () => void;
}

const loaded = new WeakSet<AudioContext>();

export const AUDIO_CONSTRAINTS: MediaTrackConstraints = {
  echoCancellation: true,
  noiseSuppression: true,
  autoGainControl: true,
  channelCount: 1,
};

export async function startMic({ audioContext, onFrame, onLevel, onLost }: MicOptions): Promise<Mic> {
  if (!loaded.has(audioContext)) {
    await audioContext.audioWorklet.addModule(workletUrl);
    loaded.add(audioContext);
  }
  const node = new AudioWorkletNode(audioContext, "pcm16-capture", { numberOfInputs: 1, numberOfOutputs: 0, channelCount: 1 });
  node.port.onmessage = (ev: MessageEvent<{ frame: ArrayBuffer; level: number }>) => {
    onFrame(ev.data.frame);
    onLevel?.(ev.data.level);
  };

  let stream: MediaStream | null = null;
  let source: MediaStreamAudioSourceNode | null = null;
  let stopped = false;
  let muted = false;

  async function attach() {
    stream?.getTracks().forEach((t) => t.stop());
    source?.disconnect();
    stream = await navigator.mediaDevices.getUserMedia({ audio: AUDIO_CONSTRAINTS });
    source = audioContext.createMediaStreamSource(stream);
    source.connect(node);
    const track = stream.getAudioTracks()[0];
    if (track) {
      track.enabled = !muted;
      track.onended = () => {
        if (!stopped) void reattach();
      };
    }
  }

  async function reattach() {
    try {
      await attach();
    } catch {
      onLost?.();
    }
  }

  const onDeviceChange = () => {
    const track = stream?.getAudioTracks()[0];
    if (!track || track.readyState === "ended") void reattach();
  };

  await attach();
  navigator.mediaDevices.addEventListener("devicechange", onDeviceChange);

  return {
    setMuted(next) {
      muted = next;
      node.port.postMessage({ muted: next });
    },
    stop() {
      stopped = true;
      navigator.mediaDevices.removeEventListener("devicechange", onDeviceChange);
      stream?.getTracks().forEach((t) => t.stop());
      source?.disconnect();
      node.port.onmessage = null;
    },
  };
}
