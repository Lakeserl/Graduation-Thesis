'use client';

import {
	FaceLandmarker,
	FilesetResolver,
	HolisticLandmarker,
	NormalizedLandmark,
} from '@mediapipe/tasks-vision';
import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export type HolisticStatus = 'idle' | 'loading' | 'ready' | 'error';

/**
 * Unified result from a single HolisticLandmarker inference pass.
 * One model replaces the previous dual-model (HandLandmarker + PoseLandmarker)
 * approach, cutting per-frame GPU/WASM workload roughly in half.
 */
export interface LightLandmarkerResult {
	/** 21 left-hand landmarks, null if not detected */
	leftHand: NormalizedLandmark[] | null;
	/** 21 right-hand landmarks, null if not detected */
	rightHand: NormalizedLandmark[] | null;
	/** 33 pose body landmarks, null if not detected */
	pose: NormalizedLandmark[] | null;
	/** 478 face-mesh landmarks, null if not detected */
	face: NormalizedLandmark[] | null;
}

/**
 * Extracted face-region data from the 478-point face mesh.
 * Each region contains [x, y, z] coordinate tuples.
 */
export interface SerializedFace {
	/** Left eye contour — 16 points */
	lE: [number, number, number][];
	/** Right eye contour — 16 points */
	rE: [number, number, number][];
	/** Left eyebrow — 10 points */
	lEb: [number, number, number][];
	/** Right eyebrow — 10 points */
	rEb: [number, number, number][];
	/** Mouth / lips contour — 40 points */
	m: [number, number, number][];
}

/** Compact landmark payload — safe to JSON.stringify and send over WS. */
export interface SerializedLandmarks {
	/** Extracted face regions (eyes, eyebrows, mouth) from 478-pt mesh */
	f: SerializedFace | null;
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

/** Single model — face mesh (478), pose (33), left hand (21), right hand (21) in one pass. */
const HOLISTIC_MODEL_URL =
	'https://storage.googleapis.com/mediapipe-models/holistic_landmarker/holistic_landmarker/float16/latest/holistic_landmarker.task';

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

// ── Pre-computed face region indices (extracted once from FaceLandmarker contour constants) ──

function _uniqueIndices(conns: { start: number; end: number }[]): number[] {
	const s = new Set<number>();
	for (const c of conns) {
		s.add(c.start);
		s.add(c.end);
	}
	return [...s].sort((a, b) => a - b);
}

function _toEdges(conns: { start: number; end: number }[]): [number, number][] {
	return conns.map((c) => [c.start, c.end]);
}

// Vertex indices for serialization (leftEye: 16, rightEye: 16, leftEyebrow: 10, rightEyebrow: 10, mouth: 40)
const FACE_LEFT_EYE_IDX = _uniqueIndices(
	FaceLandmarker.FACE_LANDMARKS_LEFT_EYE
);
const FACE_RIGHT_EYE_IDX = _uniqueIndices(
	FaceLandmarker.FACE_LANDMARKS_RIGHT_EYE
);
const FACE_LEFT_EYEBROW_IDX = _uniqueIndices(
	FaceLandmarker.FACE_LANDMARKS_LEFT_EYEBROW
);
const FACE_RIGHT_EYEBROW_IDX = _uniqueIndices(
	FaceLandmarker.FACE_LANDMARKS_RIGHT_EYEBROW
);
const FACE_MOUTH_IDX = _uniqueIndices(FaceLandmarker.FACE_LANDMARKS_LIPS);

// Connection edges for drawing
const FACE_LEFT_EYE_EDGES = _toEdges(FaceLandmarker.FACE_LANDMARKS_LEFT_EYE);
const FACE_RIGHT_EYE_EDGES = _toEdges(FaceLandmarker.FACE_LANDMARKS_RIGHT_EYE);
const FACE_LEFT_EYEBROW_EDGES = _toEdges(
	FaceLandmarker.FACE_LANDMARKS_LEFT_EYEBROW
);
const FACE_RIGHT_EYEBROW_EDGES = _toEdges(
	FaceLandmarker.FACE_LANDMARKS_RIGHT_EYEBROW
);
const FACE_MOUTH_EDGES = _toEdges(FaceLandmarker.FACE_LANDMARKS_LIPS);

/**
 * Returns true when at least one hand is present in the detection result.
 * Use this to skip frames where no signing is happening.
 */
export function hasHands(result: LightLandmarkerResult): boolean {
	return result.leftHand !== null || result.rightHand !== null;
}

export function hasFace(result: LightLandmarkerResult): boolean {
	return result.face !== null;
}

export function hasPose(result: LightLandmarkerResult): boolean {
	return result.pose !== null;
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Initialises a single MediaPipe HolisticLandmarker in VIDEO running mode.
 * One model provides face mesh (478), pose (33), and both hands (21 each)
 * in a single inference pass — much lighter than running separate models.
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
	const holisticRef = useRef<HolisticLandmarker | null>(null);
	const [innerStatus, setStatus] = useState<HolisticStatus>('idle');
	const [innerError, setError] = useState<string | null>(null);

	const disabled = options?.enabled === false;
	const status: HolisticStatus = disabled ? 'idle' : innerStatus;
	const error: string | null = disabled ? null : innerError;

	// ── Initialisation ─────────────────────────────────────────────────────────

	useEffect(() => {
		let cancelled = false;

		if (options?.enabled === false) {
			holisticRef.current?.close();
			holisticRef.current = null;
			return;
		}

		const init = async () => {
			setStatus('loading');
			setError(null);
			try {
				const vision = await FilesetResolver.forVisionTasks(VISION_WASM_URL);

				const opts: Parameters<typeof HolisticLandmarker.createFromOptions>[1] =
					{
						baseOptions: {
							modelAssetPath: HOLISTIC_MODEL_URL,
							delegate: 'GPU',
						},
						runningMode: 'VIDEO',
						minFaceDetectionConfidence: 0.5,
						minFacePresenceConfidence: 0.5,
						minPoseDetectionConfidence: 0.5,
						minPosePresenceConfidence: 0.5,
						minHandLandmarksConfidence: 0.5,
						outputFaceBlendshapes: false,
						outputPoseSegmentationMasks: false,
					};

				let holistic: HolisticLandmarker;
				try {
					holistic = await HolisticLandmarker.createFromOptions(vision, opts);
				} catch {
					console.warn(
						'[useHolisticCamera] GPU unavailable, falling back to CPU'
					);
					holistic = await HolisticLandmarker.createFromOptions(vision, {
						...opts,
						baseOptions: {
							modelAssetPath: HOLISTIC_MODEL_URL,
							delegate: 'CPU',
						},
					});
				}

				if (cancelled) {
					holistic.close();
					return;
				}

				holisticRef.current = holistic;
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
			holisticRef.current?.close();
			holisticRef.current = null;
		};
	}, [options?.enabled]);

	// ── Detect (single inference pass) ────────────────────────────────────────

	const detect = useCallback(
		(
			video: HTMLVideoElement,
			timestampMs: number
		): LightLandmarkerResult | null => {
			if (!holisticRef.current) return null;
			try {
				const r = holisticRef.current.detectForVideo(video, timestampMs);
				return {
					leftHand: r.leftHandLandmarks?.[0] ?? null,
					rightHand: r.rightHandLandmarks?.[0] ?? null,
					pose: r.poseLandmarks?.[0] ?? null,
					face: r.faceLandmarks?.[0] ?? null,
				};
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

			// Face contour regions
			if (result.face) {
				drawConnectors(result.face, FACE_LEFT_EYE_EDGES, '#00FFAA', 1);
				drawConnectors(result.face, FACE_RIGHT_EYE_EDGES, '#00FFAA', 1);
				drawConnectors(result.face, FACE_LEFT_EYEBROW_EDGES, '#AAFFAA', 1);
				drawConnectors(result.face, FACE_RIGHT_EYEBROW_EDGES, '#AAFFAA', 1);
				drawConnectors(result.face, FACE_MOUTH_EDGES, '#FF8888', 1);
			}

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
			const f = result.face;
			const extractRegion = (
				face: NormalizedLandmark[],
				indices: number[]
			): [number, number, number][] =>
				indices.map((i) => [face[i].x, face[i].y, face[i].z]);

			return {
				f: f
					? {
							lE: extractRegion(f, FACE_LEFT_EYE_IDX),
							rE: extractRegion(f, FACE_RIGHT_EYE_IDX),
							lEb: extractRegion(f, FACE_LEFT_EYEBROW_IDX),
							rEb: extractRegion(f, FACE_RIGHT_EYEBROW_IDX),
							m: extractRegion(f, FACE_MOUTH_IDX),
						}
					: null,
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
		holisticRef.current?.close();
		holisticRef.current = null;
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
			if (!hasHands(result) || !hasFace(result)) return;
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
