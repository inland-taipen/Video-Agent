// src/legacy/voice/serverTTS.ts — plays audio synthesised by the backend (/speak),
// e.g. the person's recreated (cloned) voice.
//
// If the voice service fails (quota, outage), that sentence is spoken with the
// browser voice instead, so a call never goes silent. After repeated failures
// the rest of the call stays on the browser voice and the user is told once.

import { fetchSpeech } from '../api';
import { BrowserVoiceSettings, speakOnce } from './browserTTS';
import { SpeakHandlers, TextToSpeechProvider, VoiceError } from './types';

const MAX_FAILURES = 2;

interface Item { text: string; audio: Promise<Blob> | null }

export class ServerTextToSpeech implements TextToSpeechProvider {
  readonly id: string;
  readonly label: string;
  readonly isSynthetic = true;

  private audio = new Audio();
  private pending: Item[] = [];
  private playing = false;
  private handlers: SpeakHandlers = {};
  private waiters: (() => void)[] = [];
  private abort = new AbortController();
  private pulse = 0;
  private failures = 0;
  private warned = false;

  constructor(private personaId: string, provider: string, private lang = 'en-IN', private fallback: BrowserVoiceSettings = {}) {
    this.id = provider;
    this.label = 'Recreated voice';
  }

  supported() { return true; }
  setHandlers(h: SpeakHandlers) { this.handlers = h; }

  /** True once the call has switched to the browser voice. */
  get degraded() { return this.failures >= MAX_FAILURES; }

  unlock() {
    this.audio.muted = true;
    this.audio.play().catch(() => undefined).finally(() => { this.audio.pause(); this.audio.muted = false; });
    if (typeof speechSynthesis !== 'undefined') {
      const u = new SpeechSynthesisUtterance(' '); u.volume = 0; speechSynthesis.speak(u);
    }
  }

  enqueue(text: string) {
    const clean = text.trim();
    if (!clean) return;
    // Fetch immediately (in parallel) but play strictly in order.
    this.pending.push({ text: clean, audio: this.degraded ? null : fetchSpeech(this.personaId, clean, this.abort.signal) });
    if (!this.playing) void this.pump();
  }

  private startPulse() {
    window.clearInterval(this.pulse);
    this.pulse = window.setInterval(() => this.handlers.onLevel?.(0.5 + Math.random() * 0.5), 120);
  }

  private async pump() {
    this.playing = true;
    let started = false;
    while (this.pending.length) {
      const item = this.pending[0];
      let url = '';
      if (item.audio) {
        try {
          url = URL.createObjectURL(await item.audio);
          this.failures = 0;
        } catch (err) {
          // cancel() already cleared the queue; skip this stale item.
          if ((err as Error).name === 'AbortError') { if (this.pending[0] === item) this.pending.shift(); continue; }
          this.failures += 1;
          if (!this.warned) {
            this.warned = true;
            this.handlers.onError?.(new VoiceError('service',
              'Their recreated voice is unavailable right now, so a computer voice is speaking instead.'));
          }
        }
      }
      if (!started) { started = true; this.handlers.onStart?.(); }
      this.startPulse();
      if (url) {
        await new Promise<void>((res) => {
          this.audio.onended = this.audio.onerror = () => res();
          this.audio.src = url;
          this.audio.play().catch(() => res());
        });
        URL.revokeObjectURL(url);
      } else {
        await speakOnce(item.text, this.lang, this.fallback);
      }
      window.clearInterval(this.pulse);
      if (this.pending[0] === item) this.pending.shift();
    }
    this.playing = false;
    if (started) this.handlers.onEnd?.();
    const w = this.waiters; this.waiters = []; w.forEach((f) => f());
  }

  drain(): Promise<void> {
    if (!this.playing && !this.pending.length) return Promise.resolve();
    return new Promise((res) => this.waiters.push(res));
  }

  cancel() {
    this.abort.abort();
    this.abort = new AbortController();
    this.pending = [];
    this.audio.pause();
    this.audio.onended?.(new Event('ended'));
    if (typeof speechSynthesis !== 'undefined') speechSynthesis.cancel();
    window.clearInterval(this.pulse);
  }
}
