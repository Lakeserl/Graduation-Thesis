'use client';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import {
	SerializedLandmarks,
	useHolisticCamera,
} from '@/hooks/useHolisticCamera';
import { useAuth } from '@clerk/nextjs';
import { useCallback, useEffect, useRef, useState } from 'react';
import { CameraPicker } from '../atoms/CameraPicker';
import { ConfirmationModal } from '../atoms/ConfirmationModal';
import { NoticeModal } from '../atoms/NoticeModal';

// ─── Types ────────────────────────────────────────────────────────────────────

type CalibrationPhase =
	| 'init' // websocket + camera + holistic initialising
	| 'ready' // all ready — waiting for user to click Start
	| 'collecting' // WS open, frames being sent, server counting
	| 'done' // server closed with 1000, onDone() called
	| 'error'; // fatal error

/** Connection status of the VSL/Calibration AI WebSocket. */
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
/** Send a keep-alive frame every 20 s to avoid the server's 30 s timeout. */
const KEEP_ALIVE_INTERVAL_MS = 20_000;

// ─── Component ────────────────────────────────────────────────────────────────

export interface CalibrationStepProps {
	enabled: boolean;
	onDone: () => void;
	onCancel: () => void;
}

export function CalibrationStep({
	enabled,
	onDone,
	onCancel,
}: CalibrationStepProps) {
	const { isMobile } = useBreakpoint();
	const { getToken } = useAuth();
	const { user } = useClerkUser();
	const {
		cameras,
		selectedCamId,
		selectCam,
		requestPermissions,
		permissionState,
		isEnumerating,
	} = useMediaDevicesContext();

	// ── WebSocket (lazy — only created on Start) ──────────────────────────────
	const wsRef = useRef<WebSocket | null>(null);
	const [WSStatus, setWSStatus] = useState<WsStatus>('idle');
	const keepAliveRef = useRef<ReturnType<typeof setInterval> | null>(null);
	const [progress, setProgress] = useState(0);
	const [totalFrames, setTotalFrames] = useState(60);
	const [instruction, setInstruction] = useState<string | null>(null);

	// ── Camera ────────────────────────────────────────────────────────────────
	const videoRef = useRef<HTMLVideoElement>(null);
	const canvasRef = useRef<HTMLCanvasElement>(null);
	const streamRef = useRef<MediaStream | null>(null);
	const rafRef = useRef<number | null>(null);
	const lastSendRef = useRef(0);
	const [cameraReady, setCameraReady] = useState(false);

	// ── UI ────────────────────────────────────────────────────────────────────
	const [phase, setPhase] = useState<CalibrationPhase>('init');
	const [showCancelConfirm, setShowCancelConfirm] = useState(false);
	const [forceCloseOnError, setForceCloseOnError] = useState<string | null>(
		null
	);

	// ── After connected to ws, start the camera and Holistic, and send frames ──────────────────────
	const {
		status: holisticStatus,
		detect,
		drawOnCanvas,
		destroy,
		serializeLandmarks,
	} = useHolisticCamera({
		enabled: WSStatus === 'ready',
		includesPose: true,
		includesHand: false,
	});

	// ── Teardown helper (only touches refs — no setState) ──────────────────────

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

		setWSStatus('idle');
		setPhase('init');
	}, []);

	// ── Main effect — connect / disconnect ─────────────────────────────────────

	useEffect(() => {
		if (!enabled) {
			queueMicrotask(() => teardown());
			queueMicrotask(() => setWSStatus('idle'));
			return;
		}

		queueMicrotask(() => setWSStatus('connecting'));
		let cancelled = false;

		const connect = async () => {
			if (cancelled) return;

			/** JWT token (Clerk) for authenticating with the AI server. */
			const token = await getToken();
			if (!token) {
				setForceCloseOnError('Authentication token is null');
				setWSStatus('idle');
				return;
			}

			const region = user?.area?.toLowerCase();
			if (!region) {
				setForceCloseOnError('User region is undefined');
				setWSStatus('idle');
				return;
			}

			const url = `${AI_SERVER_WS}/ws/enrollment/calibrate?token=${encodeURIComponent(token)}&region=${region}`;
			const ws = new WebSocket(url);
			wsRef.current = ws;

			ws.onopen = () => {
				if (cancelled) {
					ws.close();
					return;
				}
				setWSStatus('connected');
				console.log('[VSL/Calibration] WebSocket connected');

				// ── Keep-alive pings (prevents 30 s idle timeout) ──────────
				keepAliveRef.current = setInterval(() => {
					if (ws.readyState !== WebSocket.OPEN) return;
					// Send a minimal empty landmarks frame as heartbeat.
					ws.send(
						JSON.stringify({
							p: null,
							t: Date.now(),
						})
					);
				}, KEEP_ALIVE_INTERVAL_MS);
			};

			ws.onmessage = (event) => {
				try {
					const payload = JSON.parse(event.data as string);

					switch (payload.type) {
						case 'ready':
							setWSStatus('ready');
							setInstruction(payload.instruction);
							setTotalFrames(payload.target_frames);
							console.log(`[VSL/Calibration] Ready | region=${region}`);
							break;

						case 'progress':
							setProgress(payload.progress);
							setTotalFrames(payload.total);
							break;

						case 'done':
							ws.close();
							onDone();
							break;
					}
				} catch (e) {
					console.error('[VSL/Calibration] Parse error:', e);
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
					`[VSL/Calibration] WebSocket closed: code=${event.code} reason=${event.reason}`
				);

				// Application-level close codes (4xxx) — do not reconnect.
				if (event.code >= 4000) {
					setForceCloseOnError(
						`Connection rejected (code ${event.code}): ${event.reason}`
					);
					setWSStatus('idle');
					return;
				}

				setWSStatus('idle');
			};

			ws.onerror = () => {
				// todo: somehow to know if the connection was error then we will forceToClose
				// The close event will fire after this — reconnect logic lives there.
				console.error('[VSL/Calibration] WebSocket error');
			};
		};

		connect();

		return () => {
			cancelled = true;
			teardown();
			setWSStatus('idle');
		};
	}, [enabled, user, teardown, getToken, onDone]);

	// ── Send landmarks — call this every frame (~10 fps) ───────────────────────

	const sendPose = useCallback(
		(landmarks: Partial<SerializedLandmarks>) => {
			if (wsRef.current?.readyState !== WebSocket.OPEN || WSStatus !== 'ready')
				return;

			wsRef.current?.send(JSON.stringify({ p: landmarks.p }));
		},
		[WSStatus]
	);

	// ── Camera acquisition — re-runs when enabled or selectedCamId changes ────

	useEffect(() => {
		if (!enabled) return;

		let cancelled = false;

		const acquireCamera = async () => {
			// Stop any previous stream before opening a new one
			streamRef.current?.getTracks().forEach((t) => t.stop());
			streamRef.current = null;

			try {
				const constraints: MediaStreamConstraints = {
					video: selectedCamId
						? { deviceId: { exact: selectedCamId } }
						: {
								facingMode: 'user',
								width: { ideal: 640 },
								height: { ideal: 480 },
							},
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
				const isDenied =
					err instanceof DOMException &&
					(err.name === 'NotAllowedError' ||
						err.name === 'PermissionDeniedError');
				const msg = err instanceof Error ? err.message : 'unknown';
				setForceCloseOnError(
					isDenied
						? 'Quyền truy cập camera bị từ chối. Vui lòng cho phép trong cài đặt trình duyệt.'
						: `Không thể truy cập camera: ${msg}`
				);
			}
		};

		acquireCamera();

		return () => {
			cancelled = true;
			streamRef.current?.getTracks().forEach((t) => t.stop());
			streamRef.current = null;
			setCameraReady(false);
		};
	}, [enabled, selectedCamId]);

	// ── Combined init state — derived, no effect needed ──────────────────────

	const isInitializing =
		!cameraReady || holisticStatus !== 'ready' || WSStatus !== 'ready';

	// ── RAF loop ──────────────────────────────────────────────────────────────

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

			if (phase === 'collecting')
				sendPose(serializeLandmarks(result, performance.now()));
		};

		rafRef.current = requestAnimationFrame(loop);
	}, [detect, drawOnCanvas, serializeLandmarks, sendPose, phase]);

	// Cleanup on unmount
	useEffect(
		() => () => {
			stopLoop();
			try {
				wsRef.current?.close();
			} catch {
				// Already closed
			}
			destroy();
			streamRef.current?.getTracks().forEach((t) => t.stop());
		},
		[stopLoop, destroy]
	);

	// ── User actions ──────────────────────────────────────────────────────────

	const handleStart = useCallback(() => {
		setPhase('collecting');
		startLoop();
	}, [startLoop]);

	const handleCancelRequest = () => setShowCancelConfirm(true);

	const handleCancelConfirmed = () => {
		stopLoop();
		try {
			wsRef.current?.close();
		} catch {
			// Already closed
		}
		onCancel();
	};

	// ── Layout ────────────────────────────────────────────────────────────────

	const cameraCls = isMobile ? 'w-full aspect-[3/4]' : 'w-full aspect-video';

	// ── Render ────────────────────────────────────────────────────────────────

	return (
		<div className="flex flex-col gap-4 w-full">
			{/* ── Header ── */}
			<div className="text-center">
				<div className="text-2xl mb-1">📐</div>
				<h3 className="text-lg font-bold text-gray-900">
					Bước 1 — Hiệu chỉnh cơ thể
				</h3>
				<p className="text-sm text-gray-500 mt-0.5">
					Đứng tự nhiên để camera thấy rõ toàn bộ phần vai và tay của bạn.
				</p>
			</div>

			{/* ── Camera + canvas ── */}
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
						<p className="text-xs text-white/60">Đang khởi tạo, vui lòng chờ</p>
					</div>
				)}
			</div>

			{/* ── Camera selector + instruction ── */}
			<div className="flex items-center justify-between gap-3 min-h-7">
				<p className="text-xs text-gray-400 flex-1 leading-relaxed">
					{instruction ?? 'Đứng thẳng, giữ vai và tay trong khung hình.'}
				</p>
				<CameraPicker
					cameras={cameras}
					selectedId={selectedCamId}
					permissionState={permissionState}
					isEnumerating={isEnumerating}
					onSelect={selectCam}
					onRequestPermissions={requestPermissions}
				/>
			</div>

			{/* ── Progress bar (collecting phase only) ── */}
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

			{/* ── Actions ── */}
			<div className="flex gap-3 justify-end items-center">
				{isInitializing ? (
					<p className="text-sm text-gray-400 italic">
						Đang khởi tạo, vui lòng chờ…
					</p>
				) : (
					<>
						<button
							onClick={handleCancelRequest}
							className="px-4 py-2 text-sm rounded-xl bg-gray-100 text-gray-700 hover:bg-gray-200 transition"
						>
							Hủy bước này
						</button>

						{(phase === 'init' || phase === 'ready') && (
							<button
								onClick={handleStart}
								disabled={phase !== 'ready'}
								className="px-5 py-2 text-sm rounded-xl bg-indigo-600 text-white font-semibold hover:bg-indigo-700 transition"
							>
								Bắt đầu hiệu chỉnh
							</button>
						)}

						{phase === 'collecting' && (
							<button
								disabled
								className="px-5 py-2 text-sm rounded-xl bg-indigo-400 text-white font-semibold cursor-not-allowed opacity-80"
							>
								Đang xử lý…
							</button>
						)}
					</>
				)}
			</div>

			{/* ── Cancel confirmation modal ── */}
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
			<NoticeModal
				isOpen={forceCloseOnError !== null}
				onClose={() => {
					setForceCloseOnError(null);
					onDone();
				}}
				title="Lỗi hiệu chỉnh"
				description={
					forceCloseOnError ??
					'Đã có lỗi xảy ra trong quá trình hiệu chỉnh. Vui lòng thử lại.'
				}
				okText="Đóng"
				variant="error"
				zIndex={71}
			/>
		</div>
	);
}
