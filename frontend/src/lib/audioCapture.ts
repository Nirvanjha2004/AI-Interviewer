import { float32ToInt16Pcm } from "./audioPlayer";

const TARGET_SAMPLE_RATE = 16000;
const CHUNK_SAMPLES = 320; // 20ms at 16kHz

function downsampleTo16k(input: Float32Array, inputRate: number): Float32Array {
  if (inputRate === TARGET_SAMPLE_RATE) {
    return input;
  }
  const ratio = inputRate / TARGET_SAMPLE_RATE;
  const newLength = Math.floor(input.length / ratio);
  const output = new Float32Array(newLength);
  for (let i = 0; i < newLength; i++) {
    const start = Math.floor(i * ratio);
    const end = Math.min(input.length, Math.floor((i + 1) * ratio));
    let sum = 0;
    for (let j = start; j < end; j++) {
      sum += input[j];
    }
    output[i] = end > start ? sum / (end - start) : 0;
  }
  return output;
}

export class MicAudioCapture {
  private stream: MediaStream | null = null;
  private ctx: AudioContext | null = null;
  private processor: ScriptProcessorNode | null = null;
  private source: MediaStreamAudioSourceNode | null = null;
  private residual: Float32Array = new Float32Array(0);
  private muted = false;

  async start(
    onPcmChunk: (pcm: Int16Array) => void,
    onVolumeLevel: (rms: number) => void
  ): Promise<void> {
    this.stream = await navigator.mediaDevices.getUserMedia({
      audio: {
        channelCount: 1,
        echoCancellation: true,
        noiseSuppression: true,
        autoGainControl: true,
      },
    });

    this.ctx = new AudioContext();
    this.source = this.ctx.createMediaStreamSource(this.stream);
    // 1024-sample frame size gives smooth low-latency slices across all browsers
    this.processor = this.ctx.createScriptProcessor(1024, 1, 1);

    this.processor.onaudioprocess = (event) => {
      if (this.muted) {
        onVolumeLevel(0);
        return;
      }
      const raw = event.inputBuffer.getChannelData(0);
      const downsampled = downsampleTo16k(raw, this.ctx!.sampleRate);

      // Compute RMS volume for live UI waveform meter
      let sumSq = 0;
      for (let i = 0; i < downsampled.length; i++) {
        sumSq += downsampled[i] * downsampled[i];
      }
      onVolumeLevel(Math.sqrt(sumSq / Math.max(1, downsampled.length)));

      // Accumulate and emit exact 20ms (320-sample) 16kHz PCM frames
      const combined = new Float32Array(this.residual.length + downsampled.length);
      combined.set(this.residual);
      combined.set(downsampled, this.residual.length);

      let offset = 0;
      while (offset + CHUNK_SAMPLES <= combined.length) {
        const slice = combined.subarray(offset, offset + CHUNK_SAMPLES);
        onPcmChunk(float32ToInt16Pcm(slice));
        offset += CHUNK_SAMPLES;
      }
      this.residual = combined.slice(offset);
    };

    this.source.connect(this.processor);
    this.processor.connect(this.ctx.destination);
  }

  setMuted(muted: boolean): void {
    this.muted = muted;
  }

  stop(): void {
    this.processor?.disconnect();
    this.source?.disconnect();
    this.stream?.getTracks().forEach((t) => t.stop());
    void this.ctx?.close();
    this.processor = null;
    this.source = null;
    this.stream = null;
    this.ctx = null;
    this.residual = new Float32Array(0);
  }
}
