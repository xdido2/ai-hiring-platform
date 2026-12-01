// Minimal typings for HeadAudio (audio-driven visemes). Only what the app calls.

declare module "@met4citizen/headaudio/modules/headaudio.mjs" {
  export class HeadAudio extends AudioWorkletNode {
    constructor(
      ctx: BaseAudioContext,
      options?: {
        visemeMinMs?: number;
        visemeRampMs?: number;
        processorOptions?: Record<string, unknown>;
        parameterData?: Record<string, number>;
      },
    );
    loadModel(url: string, reset?: boolean): Promise<void>;
    update(dt: number): void;
    onvalue: ((key: string, value: number) => void) | null;
    onstarted: ((data: unknown) => void) | null;
    onended: ((data: unknown) => void) | null;
  }
}
