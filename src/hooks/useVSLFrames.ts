'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { useAuth } from '@clerk/nextjs';

import type {
	VSLStatus,
	VSLWord,
	WordCallback,
} from '@/hooks/useVSLLandmarks';

// ─── Re-exported types ──────────────────────────────────────────────────────────
// Types live in useVSLLandmarks (still imported by SocketContext / Contants).
export type { VSLStatus, VSLWord, WordCallback } from '@/hooks/useVSLLandmarks';

export interface UseVSLFramesOptions {
	/** Master on/off toggle — mirrors `callingConfig.landmarkDetectionEnabled`. */
	enabled: boolean;
	/** Called every time the AI server recognises a sign-language word. */
	onWord?: WordCallback;
	/** Called when the server sends an error message. */
	onError?: (message: string) => void;
}

// ─── Constants ────────────────────────────────────────────────────────────────

const AI_SERVER_WS = process.env.NEXT_PUBLIC_VSL_AI_WS || 'ws://localhost:8000';

/**
 * Region is pinned to 'bac' — the only trained model. The nam/trung checkpoints
 * score 0% (data-starved, 1 epoch). Re-enable per-user region selection after
 * those models are retrained (see plan follow-ups).
 * TODO(retrain-nam-trung): derive region from user.area once models are valid.
 */
const PINNED_REGION = 'bac';

/** Send a 1-byte keep-alive every 20 s; the server's cv2.imdecode rejects it
 *  (None → continue), so it only resets the 30 s idle timeout. */
const KEEP_ALIVE_INTERVAL_MS = 20_000;

const RECONNECT_DELAY_MS = 3_000;
const MAX_RECONNECT_ATTEMPTS = 5;

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Connects to the VSL AI server's **frame** WebSocket (`/ws/vsl`) when `enabled`
 * is `true` and a valid token is available.
 *
 * Call `sendFrame()` with a JPEG `Blob` of the current video frame. The server
 * runs MediaPipe **Holistic** (the SAME extractor used in training) on each
 * frame, eliminating the training/serving skew that the browser-side
 * `useHolisticCamera` (MediaPipe Tasks) introduced. Recognised words are pushed
 * back via the `onWord` callback.
 */
export function useVSLFrames({ enabled, onWord, onError }: UseVSLFramesOptions) {
	const { getToken } = useAuth();
	const [status, setStatus] = useState<VSLStatus>('idle');

	// Refs to avoid stale closures inside WebSocket callbacks.
	const wsRef = useRef<WebSocket | null>(null);
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
	const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
	const reconnectCountRef = useRef(0);
	const onWordRef = useRef(onWord);
	const onErrorRef = useRef(onError);

	useEffect(() => {
		onWordRef.current = onWord;
	}, [onWord]);

	useEffect(() => {
		onErrorRef.current = onError;
	}, [onError]);

	// ── Teardown helper (only touches refs — no setState) ──────────────────────

	const teardown = useCallback(() => {
		if (keepAliveRef.current) {
			clearInterval(keepAliveRef.current);
			keepAliveRef.current = null;
		}

		if (reconnectTimerRef.current) {
			clearTimeout(reconnectTimerRef.current);
			reconnectTimerRef.current = null;
		}

		if (wsRef.current) {
			try {
				wsRef.current.close();
			} catch {
				// Already closed
			}
			wsRef.current = null;
		}

		setStatus('idle');
		console.log('[VSL] Frame connection closed');
	}, []);

	// ── Main effect — connect / disconnect ─────────────────────────────────────

	useEffect(() => {
		if (!enabled) {
			queueMicrotask(() => teardown());
			queueMicrotask(() => setStatus('idle'));
			return;
		}

		queueMicrotask(() => setStatus('connecting'));
		let cancelled = false;

		const connect = async () => {
			if (cancelled) return;

			const token = await getToken();
			if (!token) {
				onErrorRef.current?.('Authentication token is null');
				setStatus('idle');
				return;
			}

			const url = `${AI_SERVER_WS}/ws/vsl?token=${encodeURIComponent(token)}&region=${PINNED_REGION}`;
			const ws = new WebSocket(url);
			wsRef.current = ws;

			ws.onopen = () => {
				if (cancelled) {
					ws.close();
					return;
				}
				reconnectCountRef.current = 0;
				setStatus('connected');
				console.log('[VSL] Frame WebSocket connected');

				// Keep-alive: 1 byte that the server safely discards.
				keepAliveRef.current = setInterval(() => {
					if (ws.readyState !== WebSocket.OPEN) return;
					ws.send(new Uint8Array([0]));
				}, KEEP_ALIVE_INTERVAL_MS);
			};

			ws.onmessage = (event) => {
				try {
					const msg = JSON.parse(event.data as string);

					switch (msg.type) {
						case 'status':
							if (msg.status === 'ready') {
								setStatus('ready');
								console.log(`[VSL] Ready | region=${msg.region}`);
							}
							break;

						case 'word':
							onWordRef.current?.({
								word: msg.word,
								confidence: msg.confidence,
								region: msg.region,
								timestamp: msg.timestamp,
							} as VSLWord);
							break;

						case 'error':
							onErrorRef.current?.(msg.message);
							console.error('[VSL] Server error:', msg.message);
							break;
					}
				} catch (e) {
					console.error('[VSL] Parse error:', e);
				}
			};

			ws.onclose = (event) => {
				if (cancelled) return;

				wsRef.current = null;

				if (keepAliveRef.current) {
					clearInterval(keepAliveRef.current);
					keepAliveRef.current = null;
				}

				console.log(
					`[VSL] Frame WebSocket closed: code=${event.code} reason=${event.reason}`
				);

				// Application-level close codes (4xxx) — do not reconnect.
				if (event.code >= 4000) {
					onErrorRef.current?.(
						`Connection rejected (code ${event.code}): ${event.reason}`
					);
					setStatus('idle');
					return;
				}

				if (reconnectCountRef.current < MAX_RECONNECT_ATTEMPTS) {
					reconnectCountRef.current += 1;
					const delay = RECONNECT_DELAY_MS * reconnectCountRef.current;
					console.log(
						`[VSL] Reconnecting in ${delay}ms (attempt ${reconnectCountRef.current}/${MAX_RECONNECT_ATTEMPTS})`
					);
					setStatus('connecting');
					reconnectTimerRef.current = setTimeout(connect, delay);
				} else {
					console.warn('[VSL] Max reconnect attempts reached — giving up');
					onErrorRef.current?.('Max reconnect attempts reached');
					setStatus('idle');
				}
			};

			ws.onerror = () => {
				console.error('[VSL] Frame WebSocket error');
			};
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
			setStatus('idle');
		};
	}, [enabled, teardown, getToken]);

	// ── Send a JPEG frame — call this on a throttle (~10-15 fps) ────────────────

	const sendFrame = useCallback(
		(data: Blob) => {
			if (wsRef.current?.readyState !== WebSocket.OPEN || status !== 'ready')
				return;
			wsRef.current?.send(data);
		},
		[status]
	);

	return { status, sendFrame };
}
