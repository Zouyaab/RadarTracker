// Upgrade 4: alert beeps synthesised with WebAudio (no audio files). Off until the user enables it.

export type BeepLevel = "caution" | "warning";

// [frequency Hz, duration s, gap after s]
export const PATTERNS: Record<BeepLevel, [number, number, number][]> = {
  caution: [[660, 0.18, 0.12], [660, 0.18, 0]],
  warning: [[880, 0.1, 0.06], [880, 0.1, 0.06], [880, 0.1, 0.25], [1040, 0.25, 0]],
};

type Ctx = Pick<AudioContext, "currentTime" | "createOscillator" | "createGain" | "destination" | "resume" | "state">;

export class AlertSound {
  private ctx: Ctx | null = null;
  enabled = false;
  muted = false;

  constructor(private factory: () => Ctx = () => new AudioContext()) {}

  /** Must be called from a user gesture (browser autoplay rules). */
  enable() {
    if (!this.ctx) this.ctx = this.factory();
    if (this.ctx.state === "suspended") void this.ctx.resume();
    this.enabled = true;
  }

  setMuted(m: boolean) {
    this.muted = m;
  }

  /** Schedules the pattern; returns the number of tones scheduled (0 when off or muted). */
  play(level: BeepLevel): number {
    if (!this.enabled || this.muted || !this.ctx) return 0;
    let t = this.ctx.currentTime + 0.02;
    for (const [freq, dur, gap] of PATTERNS[level]) {
      const osc = this.ctx.createOscillator();
      const gain = this.ctx.createGain();
      osc.type = level === "warning" ? "square" : "sine";
      osc.frequency.setValueAtTime(freq, t);
      gain.gain.setValueAtTime(0.0001, t);
      gain.gain.exponentialRampToValueAtTime(0.18, t + 0.01);
      gain.gain.exponentialRampToValueAtTime(0.0001, t + dur);
      osc.connect(gain);
      gain.connect(this.ctx.destination);
      osc.start(t);
      osc.stop(t + dur + 0.02);
      t += dur + gap;
    }
    return PATTERNS[level].length;
  }
}

export const alertSound = new AlertSound();
