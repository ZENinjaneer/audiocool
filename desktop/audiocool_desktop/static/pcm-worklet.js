/* The Record page's capture: runs on the browser's audio thread and hands the page the
 * samples it is given as 16-bit PCM, channels interleaved, about a quarter of a second at a time.
 *
 * What it is given is the microphone as it is, with the channels the first block of audio has
 * (one or two). For a meeting the page says how many channels there are (processorOptions:
 * {channels: 2}: the microphone on the first, the meeting's sound on the second); a channel the
 * input lacks is then silence, never a copy of the other, and time goes on while nothing arrives.
 *
 * Messages to the page:
 *   {type: 'format', channels, sampleRate}    once, with the first audio: what is really being delivered
 *   {type: 'audio', pcm: ArrayBuffer, frames} a piece of PCM (handed over, not copied)
 *   {type: 'level', peaks: [left, right]}     the loudest sample of each channel in the last 40 ms or so (0..1)
 *   {type: 'flushed'}                         after the page sent 'flush': all that was captured has been handed over
 */
'use strict';

class PcmCapture extends AudioWorkletProcessor {
  constructor(options) {
    super();
    const asked = options && options.processorOptions ? options.processorOptions.channels : 0;
    this.fixed = asked === 1 || asked === 2 ? asked : 0; // how many channels the page said there are (0: as the audio has them)
    this.channels = 0; // one or two: as the page said, or as the first block of audio has them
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
    const have = input && input.length && input[0].length ? input.length : 0; // channels that arrived
    if (!have && !this.fixed) return true; // nothing is connected yet
    if (!this.channels) {
      this.channels = this.fixed || Math.min(have, 2);
      this.buffer = new Int16Array(this.pieceFrames * this.channels);
      this.port.postMessage({ type: 'format', channels: this.channels, sampleRate });
    }
    const { channels, buffer, peaks, fixed } = this;
    const frames = have ? input[0].length : 128;
    for (let i = 0; i < frames; i++) {
      const base = this.filled * channels;
      for (let c = 0; c < channels; c++) {
        // The microphone as it is: a second channel it lacks is the first again. Channels the
        // page named: one that isn't there is silent.
        const v = c < have ? input[c][i] : fixed || !have ? 0 : input[have - 1][i];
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
