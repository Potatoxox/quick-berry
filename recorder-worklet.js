class PCMWorklet extends AudioWorkletProcessor {
  constructor() {
    super();
    this.targetSampleRate = 16000;
    this.inputSampleRate = sampleRate; // globally available in AudioWorkletGlobalScope
    this.buffer = [];
  }

  process(inputs) {
    const input = inputs[0];
    if (input.length > 0) {
      const channelData = input[0]; // mono, Float32Array

      // Downsample to 16kHz using simple linear interpolation
      const ratio = this.inputSampleRate / this.targetSampleRate;
      const outLength = Math.floor(channelData.length / ratio);
      const resampled = new Float32Array(outLength);

      for (let i = 0; i < outLength; i++) {
        const srcIndex = i * ratio;
        const idx0 = Math.floor(srcIndex);
        const idx1 = Math.min(idx0 + 1, channelData.length - 1);
        const frac = srcIndex - idx0;
        resampled[i] = channelData[idx0] * (1 - frac) + channelData[idx1] * frac;
      }

      // Convert float32 [-1,1] to int16 PCM
      const pcm16 = new Int16Array(resampled.length);
      for (let i = 0; i < resampled.length; i++) {
        const s = Math.max(-1, Math.min(1, resampled[i]));
        pcm16[i] = s < 0 ? s * 0x8000 : s * 0x7fff;
      }

      this.port.postMessage(pcm16.buffer, [pcm16.buffer]);
    }
    return true; // keep processor alive
  }
}

registerProcessor("pcm-worklet", PCMWorklet);