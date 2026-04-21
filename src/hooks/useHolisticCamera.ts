'use client';

import {
	FilesetResolver,
	HandLandmarker,
	NormalizedLandmark,
	PoseLandmarker,
} from '@mediapipe/tasks-vision';
import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export type HolisticStatus = 'idle' | 'loading' | 'ready' | 'error';

/**
 * Unified result from a single HolisticLandmarker inference pass.
 * Tracks hands (21 landmarks each) and pose/shoulders (33 landmarks).
 */
export interface LightLandmarkerResult {
	/** 21 left-hand landmarks, null if not detected */
	leftHand: NormalizedLandmark[] | null;
	/** 21 right-hand landmarks, null if not detected */
	rightHand: NormalizedLandmark[] | null;
	/** 33 pose body landmarks, null if not detected */
	pose: NormalizedLandmark[] | null;
}

/** Compact landmark payload — safe to JSON.stringify and send over WS. */
export interface SerializedLandmarks {
	/** 33 pose body points [x, y, z, visibility] */
	p: [number, number, number, number][] | null;
	/** 21 left-hand points [x, y, z] */
	l: [number, number, number][] | null;
	/** 21 right-hand points [x, y, z] */
	r: [number, number, number][] | null;
	/** Timestamp passed to detect() */
	t: number;
}

export interface UseHolisticCameraReturn {
	/** Current lifecycle status of the landmarker */
	status: HolisticStatus;
	/** Error message if status === 'error' */
	error: string | null;
	/**
	 * Process a single video frame. Returns null if not ready.
	 */
	detect: (
		video: HTMLVideoElement,
		timestampMs: number
	) => LightLandmarkerResult | null;
	/** Draw the landmark result onto a canvas element. */
	drawOnCanvas: (
		result: LightLandmarkerResult,
		canvas: HTMLCanvasElement
	) => void;
	/**
	 * Extract landmark arrays into a compact JSON-serializable object
	 * ready to send over WebSocket.
	 */
	serializeLandmarks: (
		result: LightLandmarkerResult,
		timestampMs: number
	) => SerializedLandmarks;
	/** Manually destroy the landmarker and free GPU/WASM resources. */
	destroy: () => void;
}

// ─── Constants ────────────────────────────────────────────────────────────────

const VISION_WASM_URL =
	'https://cdn.jsdelivr.net/npm/@mediapipe/tasks-vision/wasm';

/** Lightweight pose model — 33 body landmarks, no face pipeline (~3 MB). */
const POSE_MODEL_URL =
	'https://storage.googleapis.com/mediapipe-models/pose_landmarker/pose_landmarker_lite/float16/latest/pose_landmarker_lite.task';

/** Hand landmark model — 21 landmarks per hand, up to 2 hands (~8 MB). */
const HAND_MODEL_URL =
	'https://storage.googleapis.com/mediapipe-models/hand_landmarker/hand_landmarker/float16/latest/hand_landmarker.task';

// ── Module-scope drawing constants (avoids per-frame re-allocation) ───────────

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

/**
 * Returns true when at least one hand is present in the detection result.
 * Use this to skip frames where no signing is happening.
 */
export function hasHands(result: LightLandmarkerResult): boolean {
	return result.leftHand !== null || result.rightHand !== null;
}

export function hasPose(result: LightLandmarkerResult): boolean {
	return result.pose !== null;
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Initialises MediaPipe PoseLandmarker (lite) and/or HandLandmarker in VIDEO
 * running mode. Both models share the same WASM runtime and are lighter than
 * HolisticLandmarker because no face mesh pipeline is ever loaded.
 *
 * Use `includesHand` / `includesPose` to enable only the models you need.
 *
 * @example
 * ```tsx
 * const { status, detect, drawOnCanvas } = useHolisticCamera({ includesHand: true, includesPose: true });
 *
 * // Inside a requestAnimationFrame loop:
 * const result = detect(videoEl, performance.now());
 * if (result) drawOnCanvas(result, canvasEl);
 * ```
 */
export function useHolisticCamera(options?: {
	enabled?: boolean;
	/** Enable hand tracking via HandLandmarker. Default: true */
	includesHand?: boolean;
	/** Enable pose/shoulder tracking via PoseLandmarker (lite). Default: true */
	includesPose?: boolean;
}): UseHolisticCameraReturn {
	const poseRef = useRef<PoseLandmarker | null>(null);
	const handRef = useRef<HandLandmarker | null>(null);
	const [innerStatus, setStatus] = useState<HolisticStatus>('idle');
	const [innerError, setError] = useState<string | null>(null);

	const disabled = options?.enabled === false;
	const withHand = options?.includesHand !== false;
	const withPose = options?.includesPose !== false;
	const status: HolisticStatus = disabled ? 'idle' : innerStatus;
	const error: string | null = disabled ? null : innerError;

	// ── Initialisation ─────────────────────────────────────────────────────────

	useEffect(() => {
		let cancelled = false;

		if (options?.enabled === false) {
			poseRef.current?.close();
			poseRef.current = null;
			handRef.current?.close();
			handRef.current = null;
			return;
		}

		const init = async () => {
			setStatus('loading');
			setError(null);
			try {
				const vision = await FilesetResolver.forVisionTasks(VISION_WASM_URL);

				const createWithFallback = async <T extends { close(): void }>(
					createFn: (delegate: 'GPU' | 'CPU') => Promise<T>,
					label: string
				): Promise<T> => {
					try {
						return await createFn('GPU');
					} catch {
						console.warn(
							`[useHolisticCamera] GPU unavailable for ${label}, falling back to CPU`
						);
						return await createFn('CPU');
					}
				};

				const [pose, hand] = await Promise.all([
					withPose
						? createWithFallback(
								(delegate) =>
									PoseLandmarker.createFromOptions(vision, {
										baseOptions: { modelAssetPath: POSE_MODEL_URL, delegate },
										runningMode: 'VIDEO',
										numPoses: 1,
										minPoseDetectionConfidence: 0.5,
										minPosePresenceConfidence: 0.5,
										minTrackingConfidence: 0.5,
										outputSegmentationMasks: false,
									}),
								'PoseLandmarker'
							)
						: Promise.resolve(null),
					withHand
						? createWithFallback(
								(delegate) =>
									HandLandmarker.createFromOptions(vision, {
										baseOptions: { modelAssetPath: HAND_MODEL_URL, delegate },
										runningMode: 'VIDEO',
										numHands: 2,
										minHandDetectionConfidence: 0.5,
										minHandPresenceConfidence: 0.5,
										minTrackingConfidence: 0.5,
									}),
								'HandLandmarker'
							)
						: Promise.resolve(null),
				]);

				if (cancelled) {
					pose?.close();
					hand?.close();
					return;
				}

				poseRef.current = pose;
				handRef.current = hand;
				setStatus('ready');
			} catch (err) {
				if (!cancelled) {
					const message =
						err instanceof Error ? err.message : 'Failed to load landmarkers';
					console.error('[useHolisticCamera] Initialisation failed:', err);
					setError(message);
					setStatus('error');
				}
			}
		};

		init();

		return () => {
			cancelled = true;
			poseRef.current?.close();
			poseRef.current = null;
			handRef.current?.close();
			handRef.current = null;
		};
	}, [options?.enabled, withHand, withPose]);

	// ── Detect (dual model pass) ───────────────────────────────────────────────

	const detect = useCallback(
		(
			video: HTMLVideoElement,
			timestampMs: number
		): LightLandmarkerResult | null => {
			if (!poseRef.current && !handRef.current) return null;
			try {
				let pose: NormalizedLandmark[] | null = null;
				let leftHand: NormalizedLandmark[] | null = null;
				let rightHand: NormalizedLandmark[] | null = null;

				if (poseRef.current) {
					const r = poseRef.current.detectForVideo(video, timestampMs);
					pose = r.landmarks?.[0] ?? null;
				}

				if (handRef.current) {
					const r = handRef.current.detectForVideo(video, timestampMs);
					for (let i = 0; i < r.handedness.length; i++) {
						const cat = r.handedness[i]?.[0]?.categoryName;
						if (cat === 'Left') leftHand = r.landmarks[i] ?? null;
						else if (cat === 'Right') rightHand = r.landmarks[i] ?? null;
					}
				}

				return { leftHand, rightHand, pose };
			} catch (err) {
				console.error('[useHolisticCamera] detect error:', err);
				return null;
			}
		},
		[]
	);

	// ── Draw ───────────────────────────────────────────────────────────────────

	const drawOnCanvas = useCallback(
		(result: LightLandmarkerResult, canvas: HTMLCanvasElement) => {
			const ctx = canvas.getContext('2d');
			if (!ctx) return;

			const w = canvas.width;
			const h = canvas.height;
			ctx.clearRect(0, 0, w, h);

			const drawConnectors = (
				landmarks: NormalizedLandmark[],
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
					ctx.moveTo(from.x * w, from.y * h);
					ctx.lineTo(to.x * w, to.y * h);
					ctx.stroke();
				}
			};

			const drawLandmarks = (
				landmarks: NormalizedLandmark[],
				color: string,
				radius: number
			) => {
				ctx.fillStyle = color;
				for (const lm of landmarks) {
					ctx.beginPath();
					ctx.arc(lm.x * w, lm.y * h, radius, 0, Math.PI * 2);
					ctx.fill();
				}
			};

			// Pose body skeleton
			if (result.pose) {
				drawConnectors(result.pose, POSE_CONNECTIONS, '#00FF00', 2);
				drawLandmarks(result.pose.slice(11), '#FF4444', 3);
			}

			// Left hand
			if (result.leftHand) {
				drawConnectors(result.leftHand, HAND_CONNECTIONS, '#FF00FF', 2);
				drawLandmarks(result.leftHand, '#FFFFFF', 3);
			}

			// Right hand
			if (result.rightHand) {
				drawConnectors(result.rightHand, HAND_CONNECTIONS, '#00FFFF', 2);
				drawLandmarks(result.rightHand, '#FFFF00', 3);
			}
		},
		[]
	);

	// ── Serialize ─────────────────────────────────────────────────────────────

	const serializeLandmarks = useCallback(
		(
			result: LightLandmarkerResult,
			timestampMs: number
		): SerializedLandmarks => {
			return {
				p: result.pose
					? result.pose.map((lm) => [lm.x, lm.y, lm.z, lm.visibility ?? 1])
					: null,
				l: result.leftHand
					? result.leftHand.map((lm) => [lm.x, lm.y, lm.z])
					: null,
				r: result.rightHand
					? result.rightHand.map((lm) => [lm.x, lm.y, lm.z])
					: null,
				t: timestampMs,
			};
		},
		[]
	);

	// ── Manual destroy ─────────────────────────────────────────────────────────

	const destroy = useCallback(() => {
		poseRef.current?.close();
		poseRef.current = null;
		handRef.current?.close();
		handRef.current = null;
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
			result: LightLandmarkerResult,
			serialize: (r: LightLandmarkerResult, ts: number) => SerializedLandmarks,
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
