/* The Record page's capture: runs on the browser's audio thread and hands the page the
 * microphone's samples as 16-bit PCM, channels interleaved, about a quarter of a second at a time.
 *
 * Messages to the page:
 *   {type: 'format', channels, sampleRate}    once, with the first audio: what is really being delivered
 *   {type: 'audio', pcm: ArrayBuffer, frames} a piece of PCM (handed over, not copied)
 *   {type: 'level', peaks: [left, right]}     the loudest sample of each channel in the last 40 ms or so (0..1)
 *   {type: 'flushed'}                         after the page sent 'flush': all that was captured has been handed over
 */
'use strict';

class PcmCapture extends AudioWorkletProcessor {
  constructor() {
    super();
    this.channels = 0; // one or two, as the first block of audio has them
    this.pieceFrames = Math.round(sampleRate / 4);
    this.buffer = null;
    this.filled = 0; // sample frames in the buffer
    this.peaks = [0, 0];
    this.sinceLevel = 0;
    this.port.onmessage = (e) => {
      if (e.data === 'flush') { this.send(); this.port.postMessage({ type: 'flushed' }); }
    };
  }

  send() {
    if (!this.filled) return;
    const pcm = this.buffer.slice(0, this.filled * this.channels).buffer;
    this.port.postMessage({ type: 'audio', pcm, frames: this.filled }, [pcm]);
    this.filled = 0;
  }

  process(inputs) {
    const input = inputs[0];
    if (!input || !input.length || !input[0].length) return true; // nothing is connected yet
    if (!this.channels) {
      this.channels = Math.min(input.length, 2);
      this.buffer = new Int16Array(this.pieceFrames * this.channels);
      this.port.postMessage({ type: 'format', channels: this.channels, sampleRate });
    }
    const { channels, buffer, peaks } = this;
    const frames = input[0].length;
    for (let i = 0; i < frames; i++) {
      const base = this.filled * channels;
      for (let c = 0; c < channels; c++) {
        const v = input[c < input.length ? c : input.length - 1][i];
        const loud = v < 0 ? -v : v;
        if (loud > peaks[c]) peaks[c] = loud;
        buffer[base + c] = v >= 1 ? 32767 : v <= -1 ? -32768 : Math.round(v * 32767);
      }
      if (++this.filled === this.pieceFrames) this.send();
    }
    this.sinceLevel += frames;
    if (this.sinceLevel >= 2048) {
      this.port.postMessage({ type: 'level', peaks: [peaks[0], channels > 1 ? peaks[1] : peaks[0]] });
      peaks[0] = peaks[1] = 0;
      this.sinceLevel = 0;
    }
    return true;
  }
}

registerProcessor('pcm-capture', PcmCapture);
