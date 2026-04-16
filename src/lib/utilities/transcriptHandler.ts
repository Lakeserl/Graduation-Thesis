import type { DeepgramTranscript } from '@/hooks/useDeepgramSTT';

// ─── Types ────────────────────────────────────────────────────────────────────

export type TranscriptSource = 'stt' | 'sign-language';

export interface SubtitleEntry {
	/** Unique id for React key. */
	id: string;
	/** Who said it — `'local'` is the current user, `'remote'` the peer. */
	origin: 'local' | 'remote';
	/** How the transcript was generated. */
	source: TranscriptSource;
	/** Display text. */
	text: string;
	/** Unix-ms timestamp when the entry was created / last updated. */
	timestamp: number;
}

export interface TranscriptHandlerOptions {
	/** Maximum number of visible subtitle lines. @default 4 */
	maxLines?: number;
}

// ─── Handler ──────────────────────────────────────────────────────────────────

let idCounter = 0;
function nextId(): string {
	return `sub_${++idCounter}_${Date.now()}`;
}

/**
 * Pure-logic handler that converts raw `DeepgramTranscript` events into an
 * ordered list of `SubtitleEntry` items ready for display.
 *
 * It keeps a small rolling buffer and exposes an `entries` snapshot that the
 * UI can read.  The caller supplies a `notify` callback that fires every time
 * the entries change so React state can be updated.
 *
 * ```ts
 * const handler = createTranscriptHandler({ maxLines: 4 }, setEntries);
 * // later — from Deepgram callback
 * handler.pushSTT(transcript, 'remote');
 * ```
 */
export function createTranscriptHandler(
	options: TranscriptHandlerOptions,
	notify: (entries: SubtitleEntry[]) => void
) {
	const maxLines = options.maxLines ?? 4;

	let entries: SubtitleEntry[] = [];

	// Tracks the "in-progress" (interim) entry id per origin so we can
	// replace it with the next interim until a final transcript arrives.
	const pendingIdByOrigin: Record<string, string | null> = {
		local: null,
		remote: null,
	};

	// ── Internal helpers ───────────────────────────────────────────────────

	function truncate(list: SubtitleEntry[]): SubtitleEntry[] {
		return list.length > maxLines ? list.slice(list.length - maxLines) : list;
	}

	function commit(next: SubtitleEntry[]): void {
		entries = truncate(next);
		notify(entries);
	}

	// ── Public API ─────────────────────────────────────────────────────────

	/**
	 * Push a Deepgram STT transcript.
	 * - Interim results update the pending entry in-place.
	 * - Final results "seal" the entry and start a new pending slot.
	 */
	function pushSTT(
		transcript: DeepgramTranscript,
		origin: 'local' | 'remote'
	): void {
		const now = Date.now();
		const pendingId = pendingIdByOrigin[origin];

		if (!transcript.isFinal) {
			// ── Interim result — upsert the pending entry ──────────────────
			if (pendingId) {
				const next = entries.map((e) =>
					e.id === pendingId
						? { ...e, text: transcript.text, timestamp: now }
						: e
				);
				commit(next);
			} else {
				const id = nextId();
				pendingIdByOrigin[origin] = id;
				commit([
					...entries,
					{
						id,
						origin,
						source: 'stt',
						text: transcript.text,
						timestamp: now,
					},
				]);
			}
			return;
		}

		// ── Final result — seal entry ──────────────────────────────────────
		if (pendingId) {
			const next = entries.map((e) =>
				e.id === pendingId ? { ...e, text: transcript.text, timestamp: now } : e
			);
			pendingIdByOrigin[origin] = null;
			commit(next);
		} else {
			pendingIdByOrigin[origin] = null;
			commit([
				...entries,
				{
					id: nextId(),
					origin,
					source: 'stt',
					text: transcript.text,
					timestamp: now,
				},
			]);
		}
	}

	/**
	 * Push a sign-language prediction (placeholder — to be implemented).
	 */
	function pushSignLanguage(text: string, origin: 'local' | 'remote'): void {
		commit([
			...entries,
			{
				id: nextId(),
				origin,
				source: 'sign-language',
				text,
				timestamp: Date.now(),
			},
		]);
	}

	/** Clear all entries. */
	function clear(): void {
		pendingIdByOrigin.local = null;
		pendingIdByOrigin.remote = null;
		commit([]);
	}

	/** Read-only snapshot. */
	function getEntries(): SubtitleEntry[] {
		return entries;
	}

	return { pushSTT, pushSignLanguage, clear, getEntries };
}
