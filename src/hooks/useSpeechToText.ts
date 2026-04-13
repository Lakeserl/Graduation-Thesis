'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export type SpeechToTextStatus =
	| 'idle'
	| 'listening'
	| 'error'
	| 'unsupported';

export interface UseSpeechToTextOptions {
	/** BCP-47 language tag. Defaults to Vietnamese. */
	lang?: string;
	/** When true the recognition engine is active; false stops it cleanly. */
	enabled: boolean;
	/**
	 * Called each time the engine finalises a segment of speech.
	 * Guaranteed to be called with a non-empty string.
	 */
	onFinalResult?: (text: string) => void;
}

export interface UseSpeechToTextReturn {
	/** Lifecycle status of the recognition engine. */
	status: SpeechToTextStatus;
	/** Live partial text that has not yet been finalised by the engine. */
	interimText: string;
	/** Accumulated final segments since the last `clearFinal` call. */
	finalText: string;
	/** Reset the accumulated final text. */
	clearFinal: () => void;
}

// ─── Browser compatibility shim ───────────────────────────────────────────────

function getSpeechRecognitionCtor():
	| (new () => SpeechRecognition)
	| undefined {
	if (typeof window === 'undefined') return undefined;
	return (
		window.SpeechRecognition ??
		// Safari / older Chromium expose it under the webkit prefix
		(window as Window & { webkitSpeechRecognition?: new () => SpeechRecognition })
			.webkitSpeechRecognition
	);
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Thin wrapper around the Web Speech API `SpeechRecognition` interface.
 *
 * Features:
 * - Auto-restarts on `onend` so the session stays alive as long as `enabled`
 *   is true (browser will close the session after silence).
 * - Exposes interim results for a live transcript experience.
 * - Reports final segments via `onFinalResult` so callers can act immediately
 *   (e.g. send text to remote peer over the WebRTC data channel).
 *
 * @example
 * ```tsx
 * const { status, interimText } = useSpeechToText({
 *   enabled: config.speechToTextEnabled && isOpen,
 *   onFinalResult: (text) => onSendSubtitle(text),
 * });
 * ```
 */
export function useSpeechToText({
	lang = 'vi-VN',
	enabled,
	onFinalResult,
}: UseSpeechToTextOptions): UseSpeechToTextReturn {
	const [status, setStatus] = useState<SpeechToTextStatus>('idle');
	const [interimText, setInterimText] = useState('');
	const [finalText, setFinalText] = useState('');

	// Keep the callback ref-stable so the effect doesn't re-run when only the
	// callback identity changes (e.g. new anonymous function on each render).
	const onFinalResultRef = useRef(onFinalResult);
	useEffect(() => {
		onFinalResultRef.current = onFinalResult;
	});

	// Whether auto-restart is desired; set to false in cleanup so that the
	// `onend` handler doesn't trigger another `start()` after we tear down.
	const wantedRef = useRef(false);

	const clearFinal = useCallback(() => setFinalText(''), []);

	useEffect(() => {
		const Ctor = getSpeechRecognitionCtor();
		if (!Ctor) {
			setStatus('unsupported');
			return;
		}

		if (!enabled) {
			setStatus('idle');
			setInterimText('');
			return;
		}

		wantedRef.current = true;

		const recognition = new Ctor();
		recognition.lang = lang;
		recognition.continuous = true;
		recognition.interimResults = true;
		recognition.maxAlternatives = 1;

		recognition.onstart = () => setStatus('listening');

		recognition.onerror = (e: SpeechRecognitionErrorEvent) => {
			// Permanent errors — stop trying.
			if (e.error === 'not-allowed' || e.error === 'service-not-allowed') {
				wantedRef.current = false;
				setStatus('error');
			}
			// Transient errors (network, no-speech) — let `onend` auto-restart.
		};

		recognition.onend = () => {
			if (wantedRef.current) {
				// Brief delay avoids a tight restart loop when the microphone is
				// silent and the browser terminates the session immediately.
				setTimeout(() => {
					if (!wantedRef.current) return;
					try {
						recognition.start();
					} catch {
						// Already started — safe to ignore.
					}
				}, 200);
			} else {
				setStatus('idle');
				setInterimText('');
			}
		};

		recognition.onresult = (event: SpeechRecognitionEvent) => {
			let interim = '';
			for (let i = event.resultIndex; i < event.results.length; i++) {
				const result = event.results[i];
				const text = result[0].transcript.trim();
				if (!text) continue;

				if (result.isFinal) {
					setFinalText((prev) => (prev ? `${prev} ${text}` : text));
					setInterimText('');
					onFinalResultRef.current?.(text);
				} else {
					interim += (interim ? ' ' : '') + text;
				}
			}
			if (interim) setInterimText(interim);
		};

		try {
			recognition.start();
		} catch {
			setStatus('error');
		}

		return () => {
			wantedRef.current = false;
			// Detach handlers before calling stop() to prevent the auto-restart
			// logic in `onend` from firing after cleanup.
			recognition.onend = null;
			recognition.onresult = null;
			recognition.onerror = null;
			recognition.onstart = null;
			try {
				recognition.stop();
			} catch {
				// Already stopped — safe to ignore.
			}
			setStatus('idle');
			setInterimText('');
		};
	}, [enabled, lang]);

	return { status, interimText, finalText, clearFinal };
}
