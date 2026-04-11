'use client';

import {
	FilesetResolver,
	HolisticLandmarker,
	HolisticLandmarkerResult,
} from '@mediapipe/tasks-vision';
import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export type HolisticStatus = 'idle' | 'loading' | 'ready' | 'error';

/** Key face regions extracted from the 478-point mesh — eyes, eyebrows, mouth. */
export interface SerializedFace {
	leftEye: [number, number, number][];
	rightEye: [number, number, number][];
	leftEyebrow: [number, number, number][];
	rightEyebrow: [number, number, number][];
	mouth: [number, number, number][];
}

/** Compact landmark payload — safe to JSON.stringify and send over WS. */
export interface SerializedLandmarks {
	/** Key face regions: eyes, eyebrows, mouth — not all 478 mesh points */
	face: SerializedFace | null;
	/** 33 pose body points [x, y, z, visibility] */
	pose: [number, number, number, number][] | null;
	/** 21 left-hand points [x, y, z] */
	leftHand: [number, number, number][] | null;
	/** 21 right-hand points [x, y, z] */
	rightHand: [number, number, number][] | null;
	/** Timestamp passed to detect() */
	timestampMs: number;
}

export interface UseHolisticCameraReturn {
	/** Current lifecycle status of the landmarker */
	status: HolisticStatus;
	/** Error message if status === 'error' */
	error: string | null;
	/**
	 * Process a single video frame and return the landmark result.
	 * Returns null if the landmarker is not ready yet.
	 * Pass the current video element and its timestamp in milliseconds.
	 */
	detect: (
		video: HTMLVideoElement,
		timestampMs: number
	) => HolisticLandmarkerResult | null;
	/**
	 * Draw the landmark result onto a canvas element using the built-in
	 * MediaPipe drawing utilities.
	 */
	drawOnCanvas: (
		result: HolisticLandmarkerResult,
		canvas: HTMLCanvasElement
	) => void;
	/**
	 * Extract landmark arrays from a detect() result into a compact,
	 * JSON-serializable object ready to send over WebSocket.
	 */
	serializeLandmarks: (
		result: HolisticLandmarkerResult,
		timestampMs: number
	) => SerializedLandmarks;
	/** Manually destroy the landmarker and free GPU/WASM resources. */
	destroy: () => void;
}

// ─── Constants ────────────────────────────────────────────────────────────────

const VISION_WASM_URL =
	'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision/wasm';

const MODEL_ASSET_URL =
	'https://storage.googleapis.com/mediapipe-models/holistic_landmarker/holistic_landmarker/float16/latest/holistic_landmarker.task';

/**
 * Indices into MediaPipe's 468-point face mesh for sign-language-relevant
 * facial grammar markers (eyes, eyebrows, mouth).
 * Reference: https://github.com/google/mediapipe/blob/master/mediapipe/python/solutions/face_mesh_connections.py
 */
const FACE_KEY_INDICES = {
	leftEye: [
		33, 7, 163, 144, 145, 153, 154, 155, 133, 173, 157, 158, 159, 160, 161, 246,
	] as const,
	rightEye: [
		362, 382, 381, 380, 374, 373, 390, 249, 263, 466, 388, 387, 386, 385, 384,
		398,
	] as const,
	leftEyebrow: [46, 53, 52, 65, 55, 70, 63, 105, 66, 107] as const,
	rightEyebrow: [276, 283, 282, 295, 285, 300, 293, 334, 296, 336] as const,
	// outer lip + inner lip
	mouth: [
		61, 185, 40, 39, 37, 0, 267, 269, 270, 409, 291, 375, 321, 405, 314, 17, 84,
		181, 91, 146, 78, 191, 80, 81, 82, 13, 312, 311, 310, 415, 308, 324, 318,
		402, 317, 14, 87, 178, 88, 95,
	] as const,
};

const pickLandmarks = (
	landmarks: { x: number; y: number; z: number }[],
	indices: readonly number[]
): [number, number, number][] =>
	indices.map((i) => {
		const lm = landmarks[i];
		return lm ? [lm.x, lm.y, lm.z] : [0, 0, 0];
	});

/**
 * Returns true when at least one hand is present in the detection result.
 * Use this to skip frames where no signing is happening.
 */
export function hasHands(result: HolisticLandmarkerResult): boolean {
	return (
		(result.leftHandLandmarks?.length ?? 0) > 0 ||
		(result.rightHandLandmarks?.length ?? 0) > 0
	);
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Initialises a MediaPipe HolisticLandmarker in VIDEO running mode and exposes
 * a `detect` function for per-frame inference and a `drawOnCanvas` helper for
 * rendering landmarks.
 *
 * The landmarker is created once on mount and destroyed on unmount (or when
 * `destroy` is called manually). Re-mounting the hook creates a fresh instance.
 *
 * @example
 * ```tsx
 * const { status, detect, drawOnCanvas } = useHolisticCamera();
 *
 * // Inside a requestAnimationFrame loop:
 * const result = detect(videoEl, performance.now());
 * if (result) drawOnCanvas(result, canvasEl);
 * ```
 */
export function useHolisticCamera(options?: {
	enabled?: boolean;
}): UseHolisticCameraReturn {
	const landmarkerRef = useRef<HolisticLandmarker | null>(null);
	const [innerStatus, setStatus] = useState<HolisticStatus>('idle');
	const [innerError, setError] = useState<string | null>(null);

	// Derive status/error so we never call setState synchronously in an effect
	const disabled = options?.enabled === false;
	const status: HolisticStatus = disabled ? 'idle' : innerStatus;
	const error: string | null = disabled ? null : innerError;

	// ── Initialisation ─────────────────────────────────────────────────────────

	useEffect(() => {
		let cancelled = false;

		if (options?.enabled === false) {
			landmarkerRef.current?.close();
			landmarkerRef.current = null;
			// No setState here — status/error are derived above
			return;
		}

		const init = async () => {
			setStatus('loading');
			setError(null);
			try {
				const vision = await FilesetResolver.forVisionTasks(VISION_WASM_URL);

				// Try GPU (WebGL) delegate first for higher FPS; fall back to CPU.
				let holistic: HolisticLandmarker;
				try {
					holistic = await HolisticLandmarker.createFromOptions(vision, {
						baseOptions: {
							modelAssetPath: MODEL_ASSET_URL,
							delegate: 'GPU',
						},
						runningMode: 'VIDEO',
					});
				} catch {
					console.warn(
						'[useHolisticCamera] GPU delegate unavailable, falling back to CPU'
					);
					holistic = await HolisticLandmarker.createFromOptions(vision, {
						baseOptions: {
							modelAssetPath: MODEL_ASSET_URL,
							delegate: 'CPU',
						},
						runningMode: 'VIDEO',
					});
				}

				if (cancelled) {
					holistic.close();
					return;
				}

				landmarkerRef.current = holistic;
				setStatus('ready');
			} catch (err) {
				if (!cancelled) {
					const message =
						err instanceof Error
							? err.message
							: 'Failed to load holistic landmarker';
					console.error('[useHolisticCamera] Initialisation failed:', err);
					setError(message);
					setStatus('error');
				}
			}
		};

		init();

		return () => {
			cancelled = true;
			landmarkerRef.current?.close();
			landmarkerRef.current = null;
		};
	}, [options?.enabled]);

	// ── Detect ─────────────────────────────────────────────────────────────────

	const detect = useCallback(
		(
			video: HTMLVideoElement,
			timestampMs: number
		): HolisticLandmarkerResult | null => {
			if (!landmarkerRef.current) return null;
			try {
				return landmarkerRef.current.detectForVideo(video, timestampMs);
			} catch (err) {
				console.error('[useHolisticCamera] detect error:', err);
				return null;
			}
		},
		[]
	);

	// ── Draw ───────────────────────────────────────────────────────────────────

	const drawOnCanvas = useCallback(
		(result: HolisticLandmarkerResult, canvas: HTMLCanvasElement) => {
			const ctx = canvas.getContext('2d');
			if (!ctx) return;

			ctx.clearRect(0, 0, canvas.width, canvas.height);

			const drawConnectors = (
				landmarks: { x: number; y: number; z: number }[],
				connections: [number, number][],
				color: string,
				lineWidth: number
			) => {
				ctx.strokeStyle = color;
				ctx.lineWidth = lineWidth;
				for (const [a, b] of connections) {
					const from = landmarks[a];
					const to = landmarks[b];
					if (!from || !to) continue;
					ctx.beginPath();
					ctx.moveTo(from.x * canvas.width, from.y * canvas.height);
					ctx.lineTo(to.x * canvas.width, to.y * canvas.height);
					ctx.stroke();
				}
			};

			const drawLandmarks = (
				landmarks: { x: number; y: number; z: number }[],
				color: string,
				radius: number
			) => {
				ctx.fillStyle = color;
				for (const lm of landmarks) {
					ctx.beginPath();
					ctx.arc(
						lm.x * canvas.width,
						lm.y * canvas.height,
						radius,
						0,
						Math.PI * 2
					);
					ctx.fill();
				}
			};

			// Face
			if (result.faceLandmarks?.length) {
				// Draw individual face landmark points
				drawLandmarks(result.faceLandmarks[0], 'rgba(200,200,200,0.6)', 1);
			}

			// Pose
			if (result.poseLandmarks?.length) {
				const POSE_CONNECTIONS: [number, number][] = [
					[11, 13],
					[13, 15],
					[12, 14],
					[14, 16],
					[11, 12],
					[23, 24],
					[11, 23],
					[12, 24],
					[23, 25],
					[25, 27],
					[24, 26],
					[26, 28],
				];
				drawConnectors(result.poseLandmarks[0], POSE_CONNECTIONS, '#00FF00', 2);
				drawLandmarks(result.poseLandmarks[0], '#FF0000', 3);
			}

			// Left hand
			if (result.leftHandLandmarks?.length) {
				const HAND_CONNECTIONS: [number, number][] = [
					[0, 1],
					[1, 2],
					[2, 3],
					[3, 4],
					[0, 5],
					[5, 6],
					[6, 7],
					[7, 8],
					[0, 9],
					[9, 10],
					[10, 11],
					[11, 12],
					[0, 13],
					[13, 14],
					[14, 15],
					[15, 16],
					[0, 17],
					[17, 18],
					[18, 19],
					[19, 20],
					[5, 9],
					[9, 13],
					[13, 17],
				];
				drawConnectors(
					result.leftHandLandmarks[0],
					HAND_CONNECTIONS,
					'#FF00FF',
					2
				);
				drawLandmarks(result.leftHandLandmarks[0], '#FFFFFF', 3);
			}

			// Right hand
			if (result.rightHandLandmarks?.length) {
				const HAND_CONNECTIONS: [number, number][] = [
					[0, 1],
					[1, 2],
					[2, 3],
					[3, 4],
					[0, 5],
					[5, 6],
					[6, 7],
					[7, 8],
					[0, 9],
					[9, 10],
					[10, 11],
					[11, 12],
					[0, 13],
					[13, 14],
					[14, 15],
					[15, 16],
					[0, 17],
					[17, 18],
					[18, 19],
					[19, 20],
					[5, 9],
					[9, 13],
					[13, 17],
				];
				drawConnectors(
					result.rightHandLandmarks[0],
					HAND_CONNECTIONS,
					'#00FFFF',
					2
				);
				drawLandmarks(result.rightHandLandmarks[0], '#FFFF00', 3);
			}
		},
		[]
	);

	// ── Serialize ─────────────────────────────────────────────────────────────

	const serializeLandmarks = useCallback(
		(
			result: HolisticLandmarkerResult,
			timestampMs: number
		): SerializedLandmarks => ({
			face: result.faceLandmarks?.[0]
				? {
						leftEye: pickLandmarks(
							result.faceLandmarks[0],
							FACE_KEY_INDICES.leftEye
						),
						rightEye: pickLandmarks(
							result.faceLandmarks[0],
							FACE_KEY_INDICES.rightEye
						),
						leftEyebrow: pickLandmarks(
							result.faceLandmarks[0],
							FACE_KEY_INDICES.leftEyebrow
						),
						rightEyebrow: pickLandmarks(
							result.faceLandmarks[0],
							FACE_KEY_INDICES.rightEyebrow
						),
						mouth: pickLandmarks(
							result.faceLandmarks[0],
							FACE_KEY_INDICES.mouth
						),
					}
				: null,
			pose: result.poseLandmarks?.[0]
				? result.poseLandmarks[0].map((lm) => [
						lm.x,
						lm.y,
						lm.z,
						lm.visibility ?? 1,
					])
				: null,
			leftHand: result.leftHandLandmarks?.[0]
				? result.leftHandLandmarks[0].map((lm) => [lm.x, lm.y, lm.z])
				: null,
			rightHand: result.rightHandLandmarks?.[0]
				? result.rightHandLandmarks[0].map((lm) => [lm.x, lm.y, lm.z])
				: null,
			timestampMs,
		}),
		[]
	);

	// ── Manual destroy ─────────────────────────────────────────────────────────

	const destroy = useCallback(() => {
		landmarkerRef.current?.close();
		landmarkerRef.current = null;
		setStatus('idle');
		setError(null);
	}, []);

	return { status, error, detect, drawOnCanvas, serializeLandmarks, destroy };
}

// ─── Sign buffer ──────────────────────────────────────────────────────────────

export interface UseSignBufferOptions {
	/** How long to collect frames before flushing. Default: 250ms */
	intervalMs?: number;
	/** Called with the buffered frames when the interval fires and the buffer is non-empty */
	send: (frames: SerializedLandmarks[]) => void;
}

/**
 * Collects serialized landmark frames that contain hands, then fires `send`
 * with the accumulated batch every `intervalMs` (default 250ms).
 *
 * Call `push(result, serializeLandmarks, timestampMs)` from inside your RAF loop.
 * The hook handles buffering and clearing automatically.
 *
 * @example
 * ```tsx
 * const { push } = useSignBuffer({ send: (frames) => socket.emit('sign_sequence', frames) });
 *
 * // Inside RAF loop:
 * const result = detect(video, performance.now());
 * if (result) {
 *     push(result, serializeLandmarks, performance.now());
 *     drawOnCanvas(result, canvas);
 * }
 * ```
 */
export function useSignBuffer({
	intervalMs = 250,
	send,
}: UseSignBufferOptions) {
	const bufferRef = useRef<SerializedLandmarks[]>([]);
	// Keep send stable across renders so the interval doesn't need to restart
	const sendRef = useRef(send);
	useEffect(() => {
		sendRef.current = send;
	});

	// Flush every intervalMs
	useEffect(() => {
		const id = setInterval(() => {
			if (bufferRef.current.length === 0) return;
			const frames = bufferRef.current.splice(0);
			sendRef.current(frames);
		}, intervalMs);
		return () => clearInterval(id);
	}, [intervalMs]);

	/** Add one frame to the buffer. Only stored when hands are detected. */
	const push = useCallback(
		(
			result: HolisticLandmarkerResult,
			serialize: (
				r: HolisticLandmarkerResult,
				ts: number
			) => SerializedLandmarks,
			timestampMs: number
		) => {
			if (!hasHands(result)) return;
			bufferRef.current.push(serialize(result, timestampMs));
		},
		[]
	);

	/** Immediately flush whatever is buffered, regardless of the timer. */
	const flush = useCallback(() => {
		if (bufferRef.current.length === 0) return;
		const frames = bufferRef.current.splice(0);
		sendRef.current(frames);
	}, []);

	return { push, flush };
}
