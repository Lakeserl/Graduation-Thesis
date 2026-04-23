'use client';

import { useEffect, useRef } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export type CallSoundVariant = 'incoming' | 'outgoing';

interface Note {
	frequency: number;
	/** Absolute AudioContext time (seconds) */
	start: number;
	duration: number;
	/** Oscillator waveform. Defaults to 'sine'. */
	waveType?: OscillatorType;
}

// ─── Tone patterns ────────────────────────────────────────────────────────────

/** Returns the notes for one cycle and the time the next cycle should start. */
function buildCycle(
	variant: CallSoundVariant,
	baseTime: number
): { notes: Note[]; next: number } {
	if (variant === 'incoming') {
		// Classic double-ring: ring · ring · pause
		return {
			notes: [
				{ frequency: 1050, start: baseTime, duration: 0.4 },
				{ frequency: 1050, start: baseTime + 0.6, duration: 0.4 },
			],
			next: baseTime + 2.5,
		};
	}
	// Outgoing: single long tone · pause
	return {
		notes: [{ frequency: 440, start: baseTime, duration: 1.0 }],
		next: baseTime + 3.0,
	};
}

function scheduleNote(ctx: AudioContext, note: Note, volume: number) {
	const osc = ctx.createOscillator();
	const gain = ctx.createGain();
	osc.connect(gain);
	gain.connect(ctx.destination);
	osc.type = note.waveType ?? 'sine';
	osc.frequency.value = note.frequency;
	const { start, duration } = note;
	gain.gain.setValueAtTime(0, start);
	gain.gain.linearRampToValueAtTime(volume, start + 0.02);
	gain.gain.linearRampToValueAtTime(volume, start + duration - 0.02);
	gain.gain.linearRampToValueAtTime(0, start + duration);
	osc.start(start);
	osc.stop(start + duration);
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Plays a looping synthesised call tone while `isPlaying` is true.
 * Stops and cleans up the AudioContext immediately when `isPlaying` flips to false.
 * No audio asset files required — tones are generated via the Web Audio API.
 * @param volume - Gain level from 0 (silent) to 1 (full). Defaults to 0.5.
 */
export function useCallSound(
	isPlaying: boolean,
	variant: CallSoundVariant,
	volume: number = 0.5
) {
	const stopRef = useRef<(() => void) | null>(null);

	useEffect(() => {
		if (!isPlaying) {
			stopRef.current?.();
			stopRef.current = null;
			return;
		}

		const clampedVolume = Math.min(1, Math.max(0, volume));
		let stopped = false;
		const ctx = new AudioContext();
		// Some browsers suspend the context until user interaction; resume it.
		ctx.resume().catch(() => {});

		let nextBase = ctx.currentTime;

		const tick = () => {
			if (stopped) return;
			// Keep 1.5 s of audio scheduled ahead at all times.
			while (nextBase < ctx.currentTime + 1.5) {
				const { notes, next } = buildCycle(variant, nextBase);
				notes.forEach((n) => scheduleNote(ctx, n, clampedVolume));
				nextBase = next;
			}
			setTimeout(tick, 500);
		};
		tick();

		stopRef.current = () => {
			stopped = true;
			ctx.close().catch(() => {});
		};

		return () => {
			stopRef.current?.();
			stopRef.current = null;
		};
	}, [isPlaying, variant, volume]);
}
