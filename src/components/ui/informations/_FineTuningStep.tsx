'use client';

import { ConfirmationModal } from '@/components/ui/atoms/ConfirmationModal';
import { useHolisticCamera } from '@/hooks/useHolisticCamera';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { BACKEND_API_URL } from '@/lib/api/backend.api';
import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

type FineTunePhase =
	| 'init' // camera + holistic loading
	| 'ready' // camera + holistic ready; shows word list + Start button
	| 'connecting' // user clicked Start, WS connecting
	| 'instruction' // server sent instruction, about to collect frames
	| 'collecting' // actively streaming frames to backend
	| 'retry' // server rejected last batch — show retry feedback
	| 'finetuning' // all words collected; server processing model
	| 'done' // server closed 1000, onDone() called
	| 'error'; // fatal error

// ── Server → Client payloads ──────────────────────────────────────────────────
interface WsReadyPayload {
	type: 'ready';
	words: string[];
	attempts_per_word: number;
	total_instructions: number;
}
interface WsInstructionPayload {
	type: 'instruction';
	word: string;
	attempt: number;
	total_attempts: number;
	completed: number;
	total: number;
	message: string;
}
interface WsNextPayload {
	type: 'next';
	accepted: boolean;
	word: string;
	attempt: number;
	skipped?: boolean;
	completed: number;
	total: number;
	message: string;
}
interface WsRetryPayload {
	type: 'retry';
	word: string;
	attempt: number;
	retry_count: number;
	retries_left: number;
	reason: string;
	message: string;
}
interface WsFinetuningPayload {
	type: 'finetuning';
	message: string;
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
	| WsInstructionPayload
	| WsNextPayload
	| WsRetryPayload
	| WsFinetuningPayload
	| WsDonePayload
	| WsErrorPayload;

// ─── Constants ────────────────────────────────────────────────────────────────

const AI_SERVER_WS = process.env.NEXT_PUBLIC_VSL_AI_WS ?? 'ws://localhost:8000';
/** Instruction video served from the backend's static endpoint. */
const INSTRUCTION_VIDEO_BASE = `${BACKEND_API_URL}/static/instruction`;
/** Throttle frame sends to ~15 fps. */
const SEND_INTERVAL_MS = 66;

// ─── Component ────────────────────────────────────────────────────────────────

export interface FineTuningStepProps {
	token: string;
	onDone: () => void;
	onCancel: () => void;
}

export function FineTuningStep({
	token,
	onDone,
	onCancel,
}: FineTuningStepProps) {
	const { isMobile } = useBreakpoint();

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
		serializeLandmarks,
		destroy,
	} = useHolisticCamera({ includesPose: true, includesHand: true });

	// ── WebSocket (lazy) ──────────────────────────────────────────────────────
	const wsRef = useRef<WebSocket | null>(null);

	// ── Session state ─────────────────────────────────────────────────────────
	const [words, setWords] = useState<string[]>([]);
	const [currentWord, setCurrentWord] = useState<string>('');
	const [currentAttempt, setCurrentAttempt] = useState(0);
	const [totalAttempts, setTotalAttempts] = useState(3);
	const [completed, setCompleted] = useState(0);
	const [total, setTotal] = useState(0);
	const [retryReason, setRetryReason] = useState<string | null>(null);
	const [finetuningMsg, setFinetuningMsg] = useState<string>('');

	// ── UI ────────────────────────────────────────────────────────────────────
	const [phase, setPhase] = useState<FineTunePhase>('init');
	const [errorMsg, setErrorMsg] = useState<string | null>(null);
	const [showCancelConfirm, setShowCancelConfirm] = useState(false);

	// Instruction video ref for the looping preview
	const instrVideoRef = useRef<HTMLVideoElement>(null);

	// ── Camera initialisation ─────────────────────────────────────────────────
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

	// isInitializing: camera + holistic not yet ready. Avoids setState-in-effect.
	const isInitializing = !cameraReady || holisticStatus !== 'ready';

	// Reload instruction video when word changes
	useEffect(() => {
		if (instrVideoRef.current && currentWord) {
			instrVideoRef.current.load();
		}
	}, [currentWord]);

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

			if (wsRef.current?.readyState === WebSocket.OPEN) {
				const payload = serializeLandmarks(result, now);
				wsRef.current.send(JSON.stringify(payload));
			}
		};

		rafRef.current = requestAnimationFrame(loop);
	}, [detect, drawOnCanvas, serializeLandmarks]);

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
	const handleStart = useCallback(() => {
		setPhase('connecting');

		const url = `${AI_SERVER_WS}/ws/enrollment/finetune?token=${encodeURIComponent(token)}`;
		const ws = new WebSocket(url);
		wsRef.current = ws;

		ws.onopen = () => {
			startLoop();
		};

		ws.onmessage = (ev: MessageEvent<string>) => {
			let payload: WsPayload;
			try {
				payload = JSON.parse(ev.data) as WsPayload;
			} catch {
				return;
			}

			switch (payload.type) {
				case 'ready': {
					setWords(payload.words);
					setTotal(payload.total_instructions);
					setTotalAttempts(payload.attempts_per_word);
					setPhase('instruction');
					break;
				}
				case 'instruction': {
					setCurrentWord(payload.word);
					setCurrentAttempt(payload.attempt);
					setTotalAttempts(payload.total_attempts);
					setCompleted(payload.completed);
					setTotal(payload.total);
					setRetryReason(null);
					setPhase('collecting');
					break;
				}
				case 'next': {
					setCompleted(payload.completed);
					setRetryReason(null);
					// Server moves to next instruction automatically
					setPhase('collecting');
					break;
				}
				case 'retry': {
					setRetryReason(payload.reason);
					setPhase('retry');
					// Keep loop running so user can sign again; server is also waiting
					break;
				}
				case 'finetuning': {
					stopLoop();
					setFinetuningMsg(payload.message);
					setPhase('finetuning');
					break;
				}
				case 'done': {
					stopLoop();
					setPhase('done');
					ws.close();
					onDone();
					break;
				}
				case 'error': {
					stopLoop();
					setPhase('error');
					setErrorMsg(payload.message);
					break;
				}
			}
		};

		ws.onerror = () => {
			stopLoop();
			setPhase('error');
			setErrorMsg('Không thể kết nối đến máy chủ học mẫu. Vui lòng thử lại.');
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
	}, [token, startLoop, stopLoop, onDone]);

	const handleSkipWord = () => {
		if (wsRef.current?.readyState === WebSocket.OPEN) {
			wsRef.current.send(JSON.stringify({ type: 'next' }));
		}
	};

	const handleCancelRequest = () => setShowCancelConfirm(true);
	const handleCancelConfirmed = () => {
		if (wsRef.current?.readyState === WebSocket.OPEN) {
			wsRef.current.send(JSON.stringify({ type: 'stop' }));
		}
		stopLoop();
		wsRef.current?.close();
		onCancel();
	};

	// ── Derived values ────────────────────────────────────────────────────────
	const progressPct = total > 0 ? Math.min(100, (completed / total) * 100) : 0;

	// ── Layout ────────────────────────────────────────────────────────────────
	// Desktop: Instruction video | Camera side by side (each equal width)
	// Mobile: Instruction video on top, Camera below (full width each)
	const isActive = phase === 'collecting' || phase === 'retry';
	const instrVideoUrl = currentWord
		? `${INSTRUCTION_VIDEO_BASE}/${currentWord.toLowerCase()}.mp4`
		: null;

	const cameraCls = isMobile ? 'w-full aspect-video' : 'flex-1 aspect-video';
	const instrCls = isMobile ? 'w-full aspect-video' : 'flex-1 aspect-video';
	const layoutCls = isMobile ? 'flex flex-col gap-4' : 'flex flex-row gap-4';

	// ── Render ────────────────────────────────────────────────────────────────
	return (
		<div className="flex flex-col gap-4 w-full">
			{/* Header */}
			<div className="text-center">
				<div className="text-2xl mb-1">✋</div>
				<h3 className="text-lg font-bold text-gray-900">
					Bước 2 — Học mẫu ký hiệu cá nhân
				</h3>
				<p className="text-sm text-gray-500 mt-0.5">
					{phase === 'init' || phase === 'ready'
						? 'Ký lần lượt các từ theo hướng dẫn để hệ thống học nhận diện phong cách của bạn.'
						: phase === 'finetuning'
							? finetuningMsg
							: currentWord
								? `Ký từ "${currentWord.toUpperCase()}" — lần ${currentAttempt}/${totalAttempts}`
								: 'Đang chuẩn bị…'}
				</p>
			</div>

			{/* Word list (only in ready phase) */}
			{phase === 'ready' && words.length > 0 && (
				<div className="bg-gray-50 rounded-xl p-3">
					<p className="text-xs font-semibold text-gray-500 uppercase tracking-wide mb-2">
						Danh sách từ sẽ ký
					</p>
					<div className="flex flex-wrap gap-2">
						{words.map((w) => (
							<span
								key={w}
								className="px-3 py-1 bg-white border border-gray-200 rounded-full text-sm text-gray-700"
							>
								{w}
							</span>
						))}
					</div>
				</div>
			)}

			{/* Retry feedback */}
			{phase === 'retry' && retryReason && (
				<div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 text-sm text-amber-800">
					⚠️ {retryReason} — Vui lòng ký lại.
				</div>
			)}

			{/* Finetuning spinner */}
			{phase === 'finetuning' && (
				<div className="flex flex-col items-center gap-3 py-6">
					<div className="w-10 h-10 border-4 border-indigo-200 border-t-indigo-600 rounded-full animate-spin" />
					<p className="text-sm text-gray-500">
						{finetuningMsg || 'Đang học mô hình cá nhân hoá…'}
					</p>
				</div>
			)}

			{/* Camera + instruction video panels */}
			{phase !== 'ready' && phase !== 'finetuning' && phase !== 'done' && (
				<div className={layoutCls}>
					{/* Instruction video */}
					<div
						className={`relative rounded-xl overflow-hidden bg-gray-900 ${instrCls}`}
					>
						<p className="absolute top-2 left-3 text-xs text-white/70 z-10">
							Hướng dẫn
						</p>
						{instrVideoUrl ? (
							<video
								ref={instrVideoRef}
								className="w-full h-full object-contain"
								src={instrVideoUrl}
								autoPlay
								loop
								muted
								playsInline
								onError={() => {
									/* fallback handled by empty src gracefully */
								}}
							/>
						) : (
							<div className="flex items-center justify-center w-full h-full text-white/40 text-sm">
								{phase === 'init' || phase === 'connecting'
									? 'Đang chuẩn bị…'
									: 'Chờ hướng dẫn'}
							</div>
						)}
					</div>

					{/* User camera */}
					<div
						className={`relative rounded-xl overflow-hidden bg-black ${cameraCls}`}
					>
						<p className="absolute top-2 left-3 text-xs text-white/70 z-10">
							Camera của bạn
						</p>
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
				</div>
			)}

			{/* Camera-only panel when in ready phase (preview) */}
			{phase === 'ready' && (
				<div className="relative rounded-xl overflow-hidden bg-black w-full aspect-video">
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
				</div>
			)}

			{/* Progress bar */}
			{(isActive || phase === 'instruction') && total > 0 && (
				<div>
					<div className="flex justify-between text-xs text-gray-500 mb-1">
						<span>Tiến độ thu mẫu</span>
						<span>
							{completed} / {total} lần
						</span>
					</div>
					<div className="w-full h-2 bg-gray-200 rounded-full overflow-hidden">
						<div
							className="h-full bg-indigo-500 transition-all duration-300"
							style={{ width: `${progressPct}%` }}
						/>
					</div>
				</div>
			)}

			{/* Action buttons */}
			<div className="flex flex-wrap gap-3 justify-end">
				{/* Cancel always visible (except done) */}
				{phase !== 'done' && phase !== 'finetuning' && (
					<button
						onClick={handleCancelRequest}
						className="px-4 py-2 text-sm rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition"
					>
						Hủy
					</button>
				)}

				{/* Skip word (during collection) */}
				{isActive && (
					<button
						onClick={handleSkipWord}
						className="px-4 py-2 text-sm rounded-xl bg-amber-100 text-amber-700 hover:bg-amber-200 transition"
					>
						Bỏ qua từ này
					</button>
				)}

				{/* Start button */}
				{phase === 'ready' && !isInitializing && (
					<button
						onClick={handleStart}
						className="px-5 py-2 text-sm rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 transition"
					>
						Bắt đầu học mẫu
					</button>
				)}

				{(phase === 'connecting' || phase === 'instruction') && (
					<button
						disabled
						className="px-5 py-2 text-sm rounded-xl bg-indigo-400 text-white font-semibold cursor-not-allowed opacity-80"
					>
						Đang chuẩn bị…
					</button>
				)}

				{phase === 'error' && (
					<button
						onClick={() => {
							setPhase('ready');
							setErrorMsg(null);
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
				title="Bỏ qua học mẫu ký hiệu?"
				description="Hệ thống sẽ không thể cá nhân hoá nhận diện cho bạn. Bạn có thể thực hiện lại sau trong phần cài đặt."
				confirmText="Bỏ qua"
				cancelText="Tiếp tục học mẫu"
				variant="danger"
				onConfirm={handleCancelConfirmed}
				onCancel={() => setShowCancelConfirm(false)}
				zIndex={70}
			/>
		</div>
	);
}
