'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { toast } from '@/components/ui/display/Toast';
import type { SerializedLandmarks } from '@/hooks/useHolisticCamera';
import { useAuth } from '@clerk/nextjs';

// ─── Types ────────────────────────────────────────────────────────────────────

/** A recognised VSL word returned by the AI server. */
export interface VSLWord {
	/** The predicted sign-language word (e.g. "chào", "xinlỗi"). */
	word: string;
	/** Model confidence in [0, 1]. */
	confidence: number;
	/** Region dialect used for prediction. */
	region: VSLRegion;
	/** Server-side UNIX timestamp of the prediction. */
	timestamp: number;
}

export type VSLRegion = 'bac' | 'nam' | 'trung';

export type WordCallback = (word: VSLWord) => void;

/** Connection status of the VSL AI WebSocket. */
export type VSLStatus = 'idle' | 'connecting' | 'connected' | 'ready';

export interface UseVSLLandmarksOptions {
	/** Master on/off toggle — mirrors `callingConfig.landmarkDetectionEnabled`. */
	enabled: boolean;
	/** Called every time the AI server recognises a sign-language word. */
	onWord?: WordCallback;
	/** Called when the server sends an error message. */
	onError?: (message: string) => void;
}

// ─── Constants ────────────────────────────────────────────────────────────────

const AI_SERVER_WS = process.env.NEXT_PUBLIC_VSL_AI_WS || 'ws://localhost:8000';

/** Send a keep-alive frame every 20 s to avoid the server's 30 s timeout. */
const KEEP_ALIVE_INTERVAL_MS = 20_000;

/** Wait before attempting to reconnect after an unexpected close. */
const RECONNECT_DELAY_MS = 3_000;

/** Maximum consecutive reconnect attempts before giving up. */
const MAX_RECONNECT_ATTEMPTS = 5;

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Connects to the VSL AI server's landmark WebSocket when `enabled` is `true`
 * **and** a valid `token` is available.
 *
 * Call `sendLandmarks()` every frame (~10 fps) with the serialized landmarks
 * from `useHolisticCamera`. The AI server buffers frames, runs BiLSTM
 * inference, and pushes back recognised words via the `onWord` callback.
 *
 * The connection is torn down automatically when:
 * - `enabled` flips to `false`
 * - `token` becomes `null`
 * - the component unmounts
 */
export function useVSLLandmarks({
	enabled,
	onWord,
	onError,
}: UseVSLLandmarksOptions) {
	const { getToken } = useAuth();
	const { user } = useClerkUser();
	const [status, setStatus] = useState<VSLStatus>('idle');

	// Refs to avoid stale closures inside WebSocket callbacks.
	const wsRef = useRef<WebSocket | null>(null);
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
	const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
	const reconnectCountRef = useRef(0);
	const onWordRef = useRef(onWord);
	const onErrorRef = useRef(onError);

	const userPreloadRecognitionRef = useRef({
		isCalibrated: user?.isCalibrated ?? null,
		isFineTuned: user?.isFineTuned ?? null,
	});

	useEffect(() => {
		onWordRef.current = onWord;
		onErrorRef.current = onError;
		userPreloadRecognitionRef.current = {
			isCalibrated: user?.isCalibrated ?? null,
			isFineTuned: user?.isFineTuned ?? null,
		};
	}, [onWord, onError, user]);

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
		console.log('[VSL] Connection closed');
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

			/** JWT token (Clerk) for authenticating with the AI server. */
			const token = await getToken();
			if (!token) {
				onErrorRef.current?.('Authentication token is null');
				setStatus('idle');
				return;
			}

			const region = user?.area?.toLowerCase() || 'bac'; // Default to 'bac' if user or area is undefined

			const url = `${AI_SERVER_WS}/ws/vsl/landmarks?token=${encodeURIComponent(token)}&region=${region}`;
			const ws = new WebSocket(url);
			wsRef.current = ws;

			ws.onopen = () => {
				if (cancelled) {
					ws.close();
					return;
				}
				reconnectCountRef.current = 0;
				setStatus('connected');
				console.log('[VSL] WebSocket connected');

				// ── Keep-alive pings (prevents 30 s idle timeout) ──────────
				keepAliveRef.current = setInterval(() => {
					if (ws.readyState !== WebSocket.OPEN) return;
					// Send a minimal empty landmarks frame as heartbeat.
					ws.send(
						JSON.stringify({
							f: null,
							p: null,
							l: null,
							r: null,
							t: Date.now(),
						})
					);
				}, KEEP_ALIVE_INTERVAL_MS);
			};

			ws.onmessage = (event) => {
				try {
					const msg = JSON.parse(event.data as string);

					switch (msg.type) {
						case 'status':
							if (msg.status === 'ready') {
								setStatus('ready');
								console.log(
									`[VSL] Ready | region=${msg.region} mode=${msg.mode}`
								);
								if (
									userPreloadRecognitionRef.current.isCalibrated === false ||
									userPreloadRecognitionRef.current.isFineTuned === false
								) {
									toast.warning(
										'Bạn chưa hoàn tất hiệu chỉnh cá nhân hóa. Kết quả khi sử dụng "cử chỉ bằng máy học" có thể không chính xác.',
										7000
									);
								}
							}
							break;

						case 'word':
							onWordRef.current?.({
								word: msg.word,
								confidence: msg.confidence,
								region: msg.region,
								timestamp: msg.timestamp,
							});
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
					`[VSL] WebSocket closed: code=${event.code} reason=${event.reason}`
				);

				// Application-level close codes (4xxx) — do not reconnect.
				if (event.code >= 4000) {
					onErrorRef.current?.(
						`Connection rejected (code ${event.code}): ${event.reason}`
					);
					setStatus('idle');
					return;
				}

				// Unexpected close — attempt reconnect with back-off.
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
				// The close event will fire after this — reconnect logic lives there.
				console.error('[VSL] WebSocket error');
			};
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
			setStatus('idle');
		};
	}, [enabled, user, teardown, getToken, toast]);

	// ── Send landmarks — call this every frame (~10 fps) ───────────────────────

	const sendLandmarks = useCallback(
		(landmarks: SerializedLandmarks[]) => {
			if (wsRef.current?.readyState !== WebSocket.OPEN || status !== 'ready')
				return;

			wsRef.current?.send(JSON.stringify(landmarks));
		},
		[status]
	);

	return { status, sendLandmarks };
}
