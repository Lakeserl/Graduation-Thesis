'use client';

import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import {
	SerializedLandmarks,
	useHolisticCamera,
} from '@/hooks/useHolisticCamera';
import { videoMediaConfig } from '@/lib/utilities';
import { useAuth } from '@clerk/nextjs';
import { useCallback, useEffect, useRef, useState } from 'react';
import { CameraPicker } from '../atoms/CameraPicker';
import { ConfirmationModal } from '../atoms/ConfirmationModal';
import { NoticeModal } from '../atoms/NoticeModal';
import { toast } from '../display/Toast';

// ─── Types ────────────────────────────────────────────────────────────────────

type FineTunePhase =
	| 'init' // WS + camera + holistic initialising
	| 'collecting' // RAF loop running; server drives instruction cycle
	| 'learning' // when user start learning for specifies word
	| 'finetuning' // server training the personalised model
	| 'done' // server closed 1000, onDone() called
	| 'error'; // fatal error

/** Connection status of the FineTune AI WebSocket. */
export type WsStatus = 'idle' | 'connecting' | 'connected' | 'ready';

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
	/** Backend-served looping demo video URL for this word. */
	video_url?: string;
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
/** Throttle frame sends to ~15 fps. */
const SEND_INTERVAL_MS = 66;
/** Keep-alive ping every 20 s to avoid the server's 30 s idle timeout. */
const KEEP_ALIVE_INTERVAL_MS = 20_000;

// ─── Component ────────────────────────────────────────────────────────────────

export interface FineTuningStepProps {
	enabled: boolean;
	onDone: () => void;
	onCancel: () => void;
}

export function FineTuningStep({
	enabled,
	onDone,
	onCancel,
}: FineTuningStepProps) {
	const { isMobile } = useBreakpoint();
	const { getToken } = useAuth();
	const {
		cameras,
		selectedCamId,
		selectCam,
		requestPermissions,
		permissionState,
		isEnumerating,
	} = useMediaDevicesContext();

	const onDoneRef = useRef(onDone);

	// ── WebSocket (lazy — only created when enabled) ──────────────────────────
	const wsRef = useRef<WebSocket | null>(null);
	const [WSStatus, setWSStatus] = useState<WsStatus>('idle');
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);

	// ── Camera ────────────────────────────────────────────────────────────────
	const videoRef = useRef<HTMLVideoElement>(null);
	const canvasRef = useRef<HTMLCanvasElement>(null);
	const streamRef = useRef<MediaStream | null>(null);
	const rafRef = useRef<number | null>(null);
	const lastSendRef = useRef(0);
	const [cameraReady, setCameraReady] = useState(false);

	// ── Session state ─────────────────────────────────────────────────────────
	const [words, setWords] = useState<string[]>([]);
	const wordsRef = useRef<string[]>([]);
	const [currentWord, setCurrentWord] = useState<string>('');
	const [currentAttempt, setCurrentAttempt] = useState(0);
	const [totalAttempts, setTotalAttempts] = useState(3);
	const [completed, setCompleted] = useState(0);
	const [total, setTotal] = useState(0);
	const [retryReason, setRetryReason] = useState<string | null>(null);
	const [finetuningMsg, setFinetuningMsg] = useState<string>('');
	const [currentVideoURL, setCurrentVideoURL] = useState<string | null>(null);
	const [instrVideoLoading, setInstrVideoLoading] = useState(false);
	const instrVideoRef = useRef<HTMLVideoElement>(null);

	// ── UI ────────────────────────────────────────────────────────────────────
	const [phase, setPhase] = useState<FineTunePhase>('init');
	const phaseRef = useRef<FineTunePhase>('init');
	const [showCancelConfirm, setShowCancelConfirm] = useState(false);
	const [noticeModal, setNoticeModal] = useState<{
		title: string;
		description: string;
		variant: 'error' | 'info';
	} | null>(null);

	const forceCloseOnError = useCallback((message: string) => {
		setNoticeModal({
			title: 'Lỗi học mẫu',
			description: message,
			variant: 'error',
		});
	}, []);

	const forceCloseOnSuccess = useCallback((message: string) => {
		setNoticeModal({
			title: 'Học mẫu hoàn tất',
			description: message,
			variant: 'info',
		});
	}, []);

	// ── Stable callback refs (avoid re-triggering effects on parent re-renders) ──
	useEffect(() => {
		onDoneRef.current = onDone;
		phaseRef.current = phase;
		wordsRef.current = words;
	}, [onDone, phase, words]);

	// ── Holistic (enabled only after WS is ready) ─────────────────────────────
	const {
		status: holisticStatus,
		detect,
		drawOnCanvas,
		destroy,
		serializeLandmarks,
	} = useHolisticCamera({
		enabled: WSStatus === 'ready',
		includesPose: true,
		includesHand: true,
	});

	// ── Teardown helper (only touches refs — no setState) ─────────────────────
	const teardown = useCallback(() => {
		if (keepAliveRef.current) {
			clearInterval(keepAliveRef.current);
			keepAliveRef.current = null;
		}

		if (wsRef.current) {
			try {
				wsRef.current.close();
			} catch {
				// Already closed
			}
			wsRef.current = null;
		}

		instrVideoRef.current?.pause();
		streamRef.current?.getTracks().forEach((t) => t.stop());
		streamRef.current = null;

		setWSStatus('idle');
		setPhase('init');
	}, []);

	// ── Main effect — connect / disconnect ────────────────────────────────────
	useEffect(() => {
		if (!enabled) {
			queueMicrotask(() => teardown());
			queueMicrotask(() => setWSStatus('idle'));
			return;
		}

		queueMicrotask(() => setWSStatus('connecting'));
		let cancelled = false;

		const connect = async () => {
			const token = await getToken();

			if (cancelled) return;

			if (!token) {
				forceCloseOnError('Authentication token is null');
				setWSStatus('idle');
				return;
			}

			const url = `${AI_SERVER_WS}/ws/enrollment/finetune?token=${encodeURIComponent(token)}`;
			const ws = new WebSocket(url);
			wsRef.current = ws;

			let didOpen = false;

			ws.onopen = () => {
				if (cancelled) {
					ws.close();
					return;
				}
				didOpen = true;
				setWSStatus('connected');

				// Keep-alive pings to prevent the server's 30 s idle timeout.
				keepAliveRef.current = setInterval(() => {
					if (ws.readyState !== WebSocket.OPEN) return;
					ws.send(JSON.stringify({ p: null, t: Date.now() }));
				}, KEEP_ALIVE_INTERVAL_MS);
			};

			ws.onmessage = (event) => {
				try {
					const payload = JSON.parse(event.data as string) as WsPayload;

					switch (payload.type) {
						case 'ready':
							console.log('[VSL/FineTune] Session ready:', payload);
							setWSStatus('ready');
							setWords(payload.words);
							setTotalAttempts(payload.attempts_per_word);
							setTotal(payload.total_instructions);
							break;

						case 'instruction':
							console.log('[VSL/FineTune] New instruction:', payload);
							setCurrentWord(payload.word);
							setCurrentAttempt(payload.attempt);
							setTotalAttempts(payload.total_attempts);
							setCompleted(payload.completed);
							setCompleted(payload.completed);
							setRetryReason(null);
							setCurrentVideoURL(payload.video_url ?? null);
							setInstrVideoLoading(!!payload.video_url);

							if (
								payload.attempt === 1 &&
								wordsRef.current.length > 0 &&
								wordsRef.current[0] !== payload.word
							) {
								console.log(
									`[VSL/FineTune] instruction | setting collecting phase for new word (${payload.word}) from`,
									wordsRef.current
								);
								setPhase('collecting');
							} else if (payload.attempt > 1) {
								// Tự động start cho các lần 2, 3 của cùng một từ
								console.log(
									`[VSL/FineTune] Auto-starting attempt ${payload.attempt}`
								);
								ws.send(JSON.stringify({ type: 'start' }));
								setPhase('learning');
							}
							break;

						case 'next':
							console.log('[VSL/FineTune] Next result:', payload);
							setPhase('collecting');
							setCompleted(payload.completed);
							if (payload.skipped) {
								toast.error(`Bỏ qua "${payload.word}" sau nhiều lần thử.`);
							}
							break;

						case 'retry':
							console.log('[VSL/FineTune] Retry instruction:', payload);
							setRetryReason(payload.reason);
							setPhase('collecting');
							break;

						case 'finetuning':
							setFinetuningMsg(payload.message);
							setPhase('finetuning');
							break;

						case 'done':
							forceCloseOnSuccess(payload.message);
							break;

						case 'error':
							forceCloseOnError(payload.message);
							ws.close();
							break;
					}
				} catch (e) {
					console.error('[VSL/FineTune] Parse error:', e);
				}
			};

			ws.onclose = (event) => {
				if (cancelled) return;

				wsRef.current = null;

				if (keepAliveRef.current) {
					clearInterval(keepAliveRef.current);
					keepAliveRef.current = null;
				}

				if (!didOpen) {
					forceCloseOnError(
						'Không thể kết nối đến máy chủ AI. Vui lòng kiểm tra kết nối và thử lại.'
					);
					setWSStatus('idle');
					return;
				}

				if (event.code >= 4000) {
					forceCloseOnError(
						`Connection rejected (code ${event.code}): ${event.reason}`
					);
					setWSStatus('idle');
					return;
				}

				setWSStatus('idle');
			};

			ws.onerror = () => {
				// onerror fires when the connection cannot be established or drops.
				// onclose always follows — the !didOpen check there handles the force-close.
			};
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
			setWSStatus('idle');
		};
	}, [
		enabled,
		teardown,
		getToken,
		forceCloseOnError,
		forceCloseOnSuccess,
		setWords,
	]);

	// ── Reload instruction video whenever the URL changes ──────────────────────
	useEffect(() => {
		if (instrVideoRef.current && currentVideoURL) {
			instrVideoRef.current.load();
		}
	}, [currentVideoURL]);

	// ── Stop RAF loop when server transitions to finetuning ───────────────────
	const stopLoop = useCallback(() => {
		if (rafRef.current !== null) {
			cancelAnimationFrame(rafRef.current);
			rafRef.current = null;
		}
	}, []);

	useEffect(() => {
		if (phase === 'finetuning' || phase === 'init') {
			stopLoop();
		}
	}, [phase, stopLoop]);

	// ── Send frame — full {p, l, r, t} payload for hand + pose recognition ────
	const sendFrame = useCallback(
		(landmarks: SerializedLandmarks) => {
			if (
				wsRef.current?.readyState !== WebSocket.OPEN ||
				WSStatus !== 'ready' ||
				phaseRef.current !== 'learning'
			)
				return;

			console.log('[VSL/FineTune] Sending frame:', landmarks);

			wsRef.current.send(
				JSON.stringify({
					p: landmarks.p,
					l: landmarks.l,
					r: landmarks.r,
				})
			);
		},
		[WSStatus]
	);

	// ── Camera acquisition — re-runs when WSStatus becomes ready ─────────────
	useEffect(() => {
		if (!enabled || WSStatus !== 'ready') return;

		let cancelled = false;

		const acquireCamera = async () => {
			streamRef.current?.getTracks().forEach((t) => t.stop());
			streamRef.current = null;

			try {
				const constraints: MediaStreamConstraints = {
					video: videoMediaConfig(selectedCamId),
				};
				const stream = await navigator.mediaDevices.getUserMedia(constraints);

				if (cancelled) {
					stream.getTracks().forEach((t) => t.stop());
					return;
				}

				streamRef.current = stream;
				if (videoRef.current) {
					videoRef.current.srcObject = stream;
					await videoRef.current.play();
				}
				setCameraReady(true);
			} catch (err) {
				if (cancelled) return;

				const isTrueDenial =
					err instanceof DOMException &&
					(err.name === 'NotAllowedError' || err.name === 'SecurityError');
				if (isTrueDenial) {
					forceCloseOnError(
						'Quyền truy cập camera bị từ chối. Vui lòng cho phép trong cài đặt trình duyệt.'
					);
				} else {
					toast.error('Không thể khởi động camera. Vui lòng thử lại.');
				}
			}
		};

		acquireCamera();

		return () => {
			cancelled = true;
			streamRef.current?.getTracks().forEach((t) => t.stop());
			streamRef.current = null;
			setCameraReady(false);
		};
	}, [enabled, selectedCamId, WSStatus, forceCloseOnError]);

	// ── Combined init state — derived, no effect needed ──────────────────────
	const isInitializing =
		!cameraReady || holisticStatus !== 'ready' || WSStatus !== 'ready';

	// ── RAF loop ──────────────────────────────────────────────────────────────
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

			const serialized = serializeLandmarks(result, performance.now());
			sendFrame(serialized);
		};

		rafRef.current = requestAnimationFrame(loop);
	}, [detect, drawOnCanvas, serializeLandmarks, sendFrame]);

	// Cleanup on unmount
	useEffect(
		() => () => {
			stopLoop();
			destroy();
			teardown();
		},
		[stopLoop, destroy, teardown]
	);

	// ── User actions ──────────────────────────────────────────────────────────
	const handleStart = useCallback(() => {
		setPhase('collecting');
		startLoop();
	}, [startLoop]);

	const handleSkipWord = useCallback(() => {
		if (wsRef.current?.readyState !== WebSocket.OPEN || WSStatus !== 'ready')
			return;

		setPhase('collecting');

		wsRef.current.send(JSON.stringify({ type: 'next' }));
	}, [WSStatus]);

	const handleStartLearning = useCallback(() => {
		if (wsRef.current?.readyState === WebSocket.OPEN) {
			wsRef.current.send(JSON.stringify({ type: 'start' }));
			setPhase('learning');
		}
	}, []);

	const handleCancelRequest = () => setShowCancelConfirm(true);

	const handleCancelConfirmed = () => {
		if (wsRef.current?.readyState === WebSocket.OPEN)
			wsRef.current.send(JSON.stringify({ type: 'stop' }));

		stopLoop();
		teardown();
		onCancel();
	};

	// ── Layout ────────────────────────────────────────────────────────────────

	const isCollectingAndLearning =
		phase === 'collecting' || phase === 'learning';

	// On mobile outside collecting/learning, keep camera compact (landscape preview)
	// so there is room for the word list and context text.
	const cameraCls =
		isMobile && !isCollectingAndLearning
			? 'w-full aspect-[2/1]' // ~195 px tall — preview only
			: 'w-full aspect-video'; // 16:9 full panel during active collection / desktop
	const progressPct = total > 0 ? Math.min(100, (completed / total) * 100) : 0;

	// ── Render ────────────────────────────────────────────────────────────────
	return (
		<div className="flex flex-col gap-4 w-full">
			{/* ── Header ── */}
			{!isCollectingAndLearning && (
				<div className="text-center">
					<h3 className="text-lg font-bold text-gray-900">
						Bước 2 — Học mẫu ký hiệu
					</h3>
					<p className="text-sm text-gray-500 mt-0.5">
						Ký từng từ theo hướng dẫn để hệ thống học nhận diện theo phong cách
						của bạn.
					</p>
				</div>
			)}
			{/* ── Word list (collecting phase only) ── */}
			{!isCollectingAndLearning &&
				phase !== 'finetuning' &&
				words.length > 0 && (
					<div className="bg-gray-50 rounded-xl p-3">
						<p className="text-xs text-gray-500 mb-2">
							Các từ sẽ học ({words.length} từ):
						</p>
						<div className="flex flex-wrap gap-2">
							{words.map((w) => (
								<span
									key={w}
									className="px-2.5 py-1 text-sm font-medium bg-indigo-50 text-indigo-700 rounded-lg"
								>
									{w}
								</span>
							))}
						</div>
					</div>
				)}
			{!isCollectingAndLearning && phase !== 'finetuning' && (
				<div>
					<p className="text-sm text-gray-500">
						Một khi &quot;Bắt đầu học mẫu&quot;, bạn sẽ có thể vừa xem video
						hướng dẫn và làm theo trên camera, thực hiện thủ ngữ lặp đi lặp lại
						cho đến khi hệ thống nhận diện tốt nhất.
					</p>
					<p className="text-sm text-gray-500">
						Bạn có thể bỏ qua từ nào đó nếu cảm thấy khó hoặc không phù hợp,
						nhưng hãy cố gắng hoàn thành càng nhiều càng tốt để mô hình cá nhân
						hoá hiệu quả hơn nhé!
					</p>
				</div>
			)}

			{isCollectingAndLearning && (
				<p className="text-sm text-gray-500">
					Vui lòng ấn vào &quot;Bắt đầu học&quot; để bắt đầu quá trình học mẫu
					và làm theo Video hướng dẫn liên tục.
				</p>
			)}

			{/* ── Retry feedback banner ── */}
			{isCollectingAndLearning && retryReason && (
				<div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-3 text-sm text-amber-800">
					⚠️ {retryReason} | Giữ nguyên tư thế và tiếp tục thử lại.
				</div>
			)}

			{/* ── Finetuning spinner (replaces camera panel) ── */}
			{phase === 'finetuning' ? (
				<div className="flex flex-col items-center gap-3 py-8">
					<div className="w-10 h-10 border-4 border-indigo-200 border-t-indigo-600 rounded-full animate-spin" />
					<p className="text-sm font-medium text-gray-700">
						{finetuningMsg || 'Đang học mô hình cá nhân hoá…'}
					</p>
					<p className="text-xs text-gray-400">
						Quá trình này có thể mất 1–3 phút, vui lòng chờ...
					</p>
				</div>
			) : (
				<>
					{/* ── Two-panel layout when collecting, single camera otherwise ── */}
					<div
						className={
							isCollectingAndLearning
								? isMobile
									? 'flex flex-col gap-3'
									: 'flex flex-row gap-3'
								: ''
						}
					>
						{/* ── Instruction video (collecting phase only) ── */}
						{isCollectingAndLearning && (
							<div
								className={`relative rounded-xl overflow-hidden bg-black ${
									isMobile ? 'w-full aspect-video' : 'flex-1 aspect-video'
								}`}
							>
								{/* Loading overlay */}
								{instrVideoLoading && (
									<div className="absolute inset-0 z-10 flex flex-col items-center justify-center bg-black/80 text-white gap-2">
										<div className="w-8 h-8 border-4 border-white/30 border-t-white rounded-full animate-spin" />
										<p className="text-sm font-medium">
											Đang tải video hướng dẫn…
										</p>
									</div>
								)}

								{/* No-video placeholder */}
								{!currentVideoURL && !instrVideoLoading && (
									<div className="absolute inset-0 flex items-center justify-center text-white/40 text-sm">
										Không có video hướng dẫn
									</div>
								)}

								{currentVideoURL && (
									<video
										ref={instrVideoRef}
										src={currentVideoURL}
										className="absolute inset-0 w-full h-full object-cover"
										autoPlay
										loop
										muted
										playsInline
										onLoadedData={() => setInstrVideoLoading(false)}
										onPlaying={() => setInstrVideoLoading(false)}
									/>
								)}

								{/* Panel label */}
								<div className="absolute top-2 left-2 bg-black/50 text-white/80 text-xs px-2 py-1 rounded-md pointer-events-none">
									Video hướng dẫn
								</div>
							</div>
						)}

						{/* ── Camera + canvas ── */}
						<div
							className={`relative rounded-xl overflow-hidden bg-black ${
								isCollectingAndLearning
									? isMobile
										? 'w-full aspect-video'
										: 'flex-1 aspect-video'
									: cameraCls
							}`}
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

							{/* Initializing overlay */}
							{isInitializing && (
								<div className="absolute inset-0 flex flex-col items-center justify-center bg-black/60 text-white gap-2">
									<div className="w-8 h-8 border-4 border-white/30 border-t-white rounded-full animate-spin" />
									<p className="text-sm font-medium">
										{!cameraReady
											? 'Đang khởi động camera…'
											: WSStatus !== 'ready'
												? 'Đang kết nối máy chủ AI…'
												: 'Đang tải mô hình AI…'}
									</p>
									<p className="text-xs text-white/60">
										Đang khởi tạo, vui lòng chờ
									</p>
								</div>
							)}

							{/* Camera panel label (collecting phase) */}
							{isCollectingAndLearning && !isInitializing && (
								<div className="absolute top-2 left-2 bg-black/50 text-white/80 text-xs px-2 py-1 rounded-md pointer-events-none">
									Camera của bạn
								</div>
							)}

							{/* Current word + attempt overlay (collecting phase) */}
							{isCollectingAndLearning && currentWord && !isInitializing && (
								<div className="absolute bottom-3 inset-x-3 flex items-center justify-between">
									<span className="bg-black/60 text-white text-sm font-bold px-3 py-1.5 rounded-lg">
										{currentWord.toUpperCase()}
									</span>
									<span className="bg-black/40 text-white/80 text-xs px-2.5 py-1.5 rounded-lg">
										Lần {currentAttempt} / {totalAttempts}
									</span>
								</div>
							)}
						</div>
					</div>

					{/* ── Camera selector + contextual hint ── */}
					<div className="flex items-center justify-between gap-3 min-h-7">
						<p className="text-xs text-gray-400 flex-1 leading-relaxed">
							{isCollectingAndLearning && currentWord
								? `Từ "${currentWord.toUpperCase()}"— lần ${currentAttempt} / ${totalAttempts}`
								: 'Đứng thẳng, giữ tay và vai trong khung hình.'}
						</p>
						{phase === 'init' ? (
							<CameraPicker
								cameras={cameras}
								selectedId={selectedCamId}
								permissionState={permissionState}
								isEnumerating={isEnumerating}
								onSelect={selectCam}
								onRequestPermissions={requestPermissions}
								isDisabled={phase !== 'init'}
							/>
						) : (
							<button
								onClick={handleSkipWord}
								className="px-4 py-2 text-sm rounded-xl bg-amber-100 text-amber-700 hover:bg-amber-200 transition"
							>
								Bỏ qua từ này
							</button>
						)}
					</div>
				</>
			)}

			{/* ── Progress bar (collecting phase) ── */}
			{phase === 'collecting' && total > 0 && (
				<div>
					<div className="flex justify-between text-xs text-gray-500 mb-1">
						<span>Tiến độ học mẫu…</span>
						<span>
							{completed} / {total}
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

			{/* ── Actions ── */}
			<div className="flex gap-3 justify-end items-center">
				{isInitializing ? (
					<p className="text-sm text-gray-400 italic">
						Đang khởi tạo, vui lòng chờ…
					</p>
				) : phase === 'finetuning' ? (
					<p className="text-sm text-gray-400 italic">Đang xử lý mô hình…</p>
				) : (
					<>
						{!isInitializing && !isCollectingAndLearning && (
							<div>
								<button
									onClick={handleCancelRequest}
									className="px-4 py-2 text-sm rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition"
								>
									Hủy bước này
								</button>
								<button
									onClick={handleStart}
									disabled={isInitializing}
									className="px-4 py-2 text-sm rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 transition"
								>
									Bắt đầu học mẫu
								</button>
							</div>
						)}

						{isCollectingAndLearning && (
							<>
								<button
									onClick={handleCancelRequest}
									className="px-4 py-2 text-sm rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition"
								>
									Hủy
								</button>
								<button
									className="px-4 py-2 text-sm rounded-xl bg-indigo-600 hover:bg-indigo-700 transition text-white font-semibold cursor-not-allowed opacity-80 disabled:bg-indigo-600 disabled:hover:bg-indigo-700 disabled:cursor-not-allowed disabled:opacity-70"
									disabled={phase === 'learning'}
									onClick={handleStartLearning}
								>
									{phase === 'learning' ? 'Đang nhận diện…' : 'Bắt đầu học'}
								</button>
							</>
						)}
					</>
				)}
			</div>

			{/* ── Cancel confirmation modal ── */}
			<ConfirmationModal
				isOpen={showCancelConfirm}
				onClose={() => setShowCancelConfirm(false)}
				title="Bỏ qua học mẫu ký hiệu?"
				description="Hệ thống sẽ không thể cá nhân hoá nhận diện cho bạn. Bạn có thể thực hiện lại sau trong phần cài đặt."
				confirmText="Xác nhận hủy"
				cancelText="Tiếp tục học mẫu"
				variant="danger"
				onConfirm={handleCancelConfirmed}
				onCancel={() => setShowCancelConfirm(false)}
				zIndex={70}
			/>
			<NoticeModal
				isOpen={noticeModal !== null}
				onClose={() => {
					setNoticeModal(null);
					onDoneRef.current();
					teardown();
				}}
				title={noticeModal?.title ?? 'Nhắc nhở'}
				description={
					noticeModal?.description ??
					'Nhắc nhở: đây là nhắc nhở, vui lòng đọc kỹ nhắc nhở trước khi bị tiếp tục nhắc nhở.'
				}
				okText="Đóng"
				variant={noticeModal?.variant ?? 'info'}
				zIndex={71}
			/>
		</div>
	);
}
