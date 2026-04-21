'use client';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { ConfirmationModal } from '@/components/ui/atoms/ConfirmationModal';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useHolisticCamera } from '@/hooks/useHolisticCamera';
import { useAuth } from '@clerk/nextjs';
import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

type CalibrationPhase =
	| 'init' // camera + holistic initialising
	| 'ready' // camera + holistic ready — waiting for user to click Start
	| 'connecting' // user clicked Start, WS connecting
	| 'collecting' // WS open, frames being sent, server counting
	| 'done' // server closed with 1000, onDone() called
	| 'error'; // fatal error

/** Connection status of the VSL AI WebSocket. */
export type WsStatus = 'idle' | 'connecting' | 'connected' | 'ready';

interface WsReadyPayload {
	type: 'ready';
	instruction: string;
	target_frames: number;
}
interface WsProgressPayload {
	type: 'progress';
	progress: number;
	total: number;
}
interface WsDonePayload {
	type: 'done';
	message: string;
}
interface WsErrorPayload {
	type: 'error';
	message: string;
}
type WsPayload =
	| WsReadyPayload
	| WsProgressPayload
	| WsDonePayload
	| WsErrorPayload;

// ─── Constants ────────────────────────────────────────────────────────────────

const AI_SERVER_WS = process.env.NEXT_PUBLIC_VSL_AI_WS ?? 'ws://localhost:8000';
/** Throttle frame sends to ~15 fps. */
const SEND_INTERVAL_MS = 66;

// ─── Component ────────────────────────────────────────────────────────────────

export interface CalibrationStepProps {
	onDone: () => void;
	onCancel: () => void;
}

export function CalibrationStep({ onDone, onCancel }: CalibrationStepProps) {
	const { isMobile } = useBreakpoint();
	const { getToken } = useAuth();
	const { user } = useClerkUser();

	const [status, setStatus] = useState<WsStatus>('idle');

	// ── Camera ────────────────────────────────────────────────────────────────
	const videoRef = useRef<HTMLVideoElement>(null);
	const canvasRef = useRef<HTMLCanvasElement>(null);
	const streamRef = useRef<MediaStream | null>(null);
	const rafRef = useRef<number | null>(null);
	const lastSendRef = useRef(0);
	const [cameraReady, setCameraReady] = useState(false);

	const {
		status: holisticStatus,
		detect,
		drawOnCanvas,
		destroy,
	} = useHolisticCamera({
		includesPose: true,
		includesHand: false,
	});

	// ── WebSocket (lazy — only created on Start) ──────────────────────────────
	const wsRef = useRef<WebSocket | null>(null);
	const [progress, setProgress] = useState(0);
	const [totalFrames, setTotalFrames] = useState(60);

	// ── UI ────────────────────────────────────────────────────────────────────
	const [phase, setPhase] = useState<CalibrationPhase>('init');
	const [errorMsg, setErrorMsg] = useState<string | null>(null);
	const [showCancelConfirm, setShowCancelConfirm] = useState(false);

	// ── Camera initialisation (eager — shows preview while user reads instructions) ──
	useEffect(() => {
		let cancelled = false;
		let stream: MediaStream | null = null;

		const init = async () => {
			try {
				stream = await navigator.mediaDevices.getUserMedia({
					video: {
						facingMode: 'user',
						width: { ideal: 640 },
						height: { ideal: 480 },
					},
				});
				if (cancelled) {
					stream.getTracks().forEach((t) => t.stop());
					return;
				}
				streamRef.current = stream;
				if (videoRef.current) {
					videoRef.current.srcObject = stream;
					await videoRef.current.play();
					setCameraReady(true);
				}
			} catch (err) {
				if (!cancelled) {
					setPhase('error');
					setErrorMsg(
						`Không thể truy cập camera: ${err instanceof Error ? err.message : 'unknown'}`
					);
				}
			}
		};

		init();

		return () => {
			cancelled = true;
			stream?.getTracks().forEach((t) => t.stop());
			streamRef.current = null;
		};
	}, []);

	// isInitializing: camera + holistic not yet ready. Used to drive overlays without a setState-in-effect.
	const isInitializing = !cameraReady || holisticStatus !== 'ready';

	// ── RAF frame loop ────────────────────────────────────────────────────────
	const stopLoop = useCallback(() => {
		if (rafRef.current !== null) {
			cancelAnimationFrame(rafRef.current);
			rafRef.current = null;
		}
	}, []);

	const startLoop = useCallback(() => {
		const loop = (now: number) => {
			rafRef.current = requestAnimationFrame(loop);

			const video = videoRef.current;
			const canvas = canvasRef.current;
			if (
				!video ||
				!canvas ||
				video.readyState < HTMLMediaElement.HAVE_CURRENT_DATA
			)
				return;

			if (
				canvas.width !== video.videoWidth ||
				canvas.height !== video.videoHeight
			) {
				canvas.width = video.videoWidth;
				canvas.height = video.videoHeight;
			}

			const result = detect(video, now);
			if (!result) return;

			drawOnCanvas(result, canvas);

			if (now - lastSendRef.current < SEND_INTERVAL_MS) return;
			lastSendRef.current = now;

			if (wsRef.current?.readyState === WebSocket.OPEN && result.pose) {
				const p = result.pose.map((lm) => [
					lm.x,
					lm.y,
					lm.z,
					lm.visibility ?? 1,
				]);
				wsRef.current.send(JSON.stringify({ p }));
			}
		};

		rafRef.current = requestAnimationFrame(loop);
	}, [detect, drawOnCanvas]);

	// Cleanup on unmount
	useEffect(
		() => () => {
			stopLoop();
			wsRef.current?.close();
			destroy();
		},
		[stopLoop, destroy]
	);

	// ── User actions ──────────────────────────────────────────────────────────
	const handleStart = useCallback(async () => {
		const token = await getToken();

		setPhase('connecting');

		const url = `${AI_SERVER_WS}/ws/enrollment/calibrate?token=${encodeURIComponent(token)}&region=${region}`;
		const ws = new WebSocket(url);
		wsRef.current = ws;

		ws.onopen = () => {
			setPhase('collecting');
			startLoop();
		};

		ws.onmessage = (ev: MessageEvent<string>) => {
			let payload: WsPayload;
			try {
				payload = JSON.parse(ev.data) as WsPayload;
			} catch {
				return;
			}

			if (payload.type === 'ready') {
				setTotalFrames(payload.target_frames);
			} else if (payload.type === 'progress') {
				setProgress(payload.progress);
				setTotalFrames(payload.total);
			} else if (payload.type === 'done') {
				stopLoop();
				setPhase('done');
				ws.close();
				onDone();
			} else if (payload.type === 'error') {
				stopLoop();
				setPhase('error');
				setErrorMsg(payload.message);
			}
		};

		ws.onerror = () => {
			stopLoop();
			setPhase('error');
			setErrorMsg(
				'Không thể kết nối đến máy chủ hiệu chỉnh. Vui lòng thử lại.'
			);
		};

		ws.onclose = (ev) => {
			if (ev.code !== 1000) {
				setPhase((prev) => {
					if (prev === 'done' || prev === 'error') return prev;
					setErrorMsg(`Kết nối bị ngắt (${ev.code}). Vui lòng thử lại.`);
					return 'error';
				});
			}
		};
	}, [startLoop, stopLoop, onDone, getToken]);

	const handleCancelRequest = () => setShowCancelConfirm(true);
	const handleCancelConfirmed = () => {
		stopLoop();
		wsRef.current?.close();
		onCancel();
	};

	// ── Layout ────────────────────────────────────────────────────────────────
	const cameraCls = isMobile ? 'w-full aspect-[3/4]' : 'w-full aspect-video';

	// ── Render ────────────────────────────────────────────────────────────────
	return (
		<div className="flex flex-col gap-4 w-full">
			{/* Header */}
			<div className="text-center">
				<div className="text-2xl mb-1">📐</div>
				<h3 className="text-lg font-bold text-gray-900">
					Bước 1 — Hiệu chỉnh cơ thể
				</h3>
				<p className="text-sm text-gray-500 mt-0.5">
					Đứng tự nhiên để camera thấy rõ toàn bộ phần vai và tay của bạn.
				</p>
			</div>

			{/* Camera + canvas */}
			<div
				className={`relative rounded-xl overflow-hidden bg-black ${cameraCls}`}
			>
				<video
					ref={videoRef}
					className="absolute inset-0 w-full h-full object-cover"
					style={{ transform: 'scaleX(-1)' }}
					autoPlay
					muted
					playsInline
				/>
				<canvas
					ref={canvasRef}
					className="absolute inset-0 w-full h-full object-cover pointer-events-none"
					style={{ transform: 'scaleX(-1)' }}
				/>

				{/* Loading overlay */}
				{(isInitializing || phase === 'connecting') && (
					<div className="absolute inset-0 flex flex-col items-center justify-center bg-black/60 text-white gap-2">
						<div className="w-8 h-8 border-4 border-white/30 border-t-white rounded-full animate-spin" />
						<p className="text-sm text-center px-4">
							{phase === 'connecting'
								? 'Đang kết nối máy chủ…'
								: !cameraReady
									? 'Đang khởi động camera…'
									: holisticStatus === 'loading'
										? 'Đang tải mô hình AI…'
										: 'Vui lòng chờ…'}
						</p>
					</div>
				)}

				{/* Error overlay */}
				{phase === 'error' && (
					<div className="absolute inset-0 flex items-center justify-center bg-black/70 text-white p-4">
						<p className="text-sm text-center text-red-300">{errorMsg}</p>
					</div>
				)}
			</div>

			{/* Progress bar */}
			{phase === 'collecting' && (
				<div>
					<div className="flex justify-between text-xs text-gray-500 mb-1">
						<span>Đang thu thập dữ liệu vai…</span>
						<span>
							{progress} / {totalFrames}
						</span>
					</div>
					<div className="w-full h-2 bg-gray-200 rounded-full overflow-hidden">
						<div
							className="h-full bg-indigo-500 transition-all duration-300"
							style={{
								width: `${Math.min(100, (progress / totalFrames) * 100)}%`,
							}}
						/>
					</div>
				</div>
			)}

			{/* Actions */}
			<div className="flex gap-3 justify-end">
				<button
					onClick={handleCancelRequest}
					disabled={phase === 'done'}
					className="px-4 py-2 text-sm rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition disabled:opacity-40"
				>
					Hủy
				</button>

				{phase === 'ready' && !isInitializing && (
					<button
						onClick={handleStart}
						className="px-5 py-2 text-sm rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 transition"
					>
						Bắt đầu hiệu chỉnh
					</button>
				)}

				{(phase === 'connecting' || phase === 'collecting') && (
					<button
						disabled
						className="px-5 py-2 text-sm rounded-xl bg-indigo-400 text-white font-semibold cursor-not-allowed opacity-80"
					>
						Đang xử lý…
					</button>
				)}

				{phase === 'error' && (
					<button
						onClick={() => {
							setPhase('ready');
							setErrorMsg(null);
							setProgress(0);
						}}
						className="px-5 py-2 text-sm rounded-xl bg-red-500 text-white font-semibold hover:bg-red-600 transition"
					>
						Thử lại
					</button>
				)}
			</div>

			{/* Cancel confirmation */}
			<ConfirmationModal
				isOpen={showCancelConfirm}
				onClose={() => setShowCancelConfirm(false)}
				title="Bỏ qua hiệu chỉnh?"
				description="Nếu bỏ qua, độ chính xác nhận diện ngôn ngữ ký hiệu sẽ thấp hơn. Bạn có thể thực hiện lại sau trong phần cài đặt."
				confirmText="Bỏ qua"
				cancelText="Tiếp tục hiệu chỉnh"
				variant="danger"
				onConfirm={handleCancelConfirmed}
				onCancel={() => setShowCancelConfirm(false)}
				zIndex={70}
			/>
		</div>
	);
}
