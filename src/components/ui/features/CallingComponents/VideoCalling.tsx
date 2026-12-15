'use client';

import { BackSVG } from '@/components/svg/BackSVG';
import { DotsVerticalSVG } from '@/components/svg/DotsVerticalSVG';
import { EyeSVG } from '@/components/svg/EyeSVG';
import { MicrophoneOffSVG } from '@/components/svg/MicrophoneOffSVG';
import { RejectCallSVG } from '@/components/svg/RejectCallSVG';
import { ResizeHandleSVG } from '@/components/svg/ResizeHandleSVG';
import { SignLanguageSVG } from '@/components/svg/SignLanguageSVG';
import { SpeechToTextSVG } from '@/components/svg/SpeechToTextSVG';
import { VideoOffSVG } from '@/components/svg/VideoOffSVG';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import {
	useDeepgramSTT,
	type DeepgramTranscript,
	type STTStatus,
	type TranscriptCallback,
} from '@/hooks/useDeepgramSTT';
import { useHolisticCamera } from '@/hooks/useHolisticCamera';
import { useVSLFrames } from '@/hooks/useVSLFrames';
import { VSLWord, type VSLStatus } from '@/hooks/useVSLLandmarks';
import { useCallingConfig } from '@/lib/callingConfig';
import Constants from '@/lib/constants/Contants';
import {
	createTranscriptHandler,
	type SubtitleEntry,
} from '@/lib/utilities/transcriptHandler';
import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AvatarFrame } from '../../display/AvatarFrame';
import { CallingSettingsModal } from './CallingSettingsModal';
import { MediaControls } from './MediaControls';
import { SubtitleOverlay } from './SubtitleOverlay';

// ─── Constants ────────────────────────────────────────────────────────────────

const CORNER_MARGIN = 12;
const LOCAL_W_MOBILE = 120;
const LOCAL_H_MOBILE = 160;
const LOCAL_W_DESKTOP = 200;
const LOCAL_H_DESKTOP = 150;

// ── Server-side recognition: downscaled JPEG frames sent to /ws/vsl ──────────
/** Minimum gap between outbound recognition frames (≈15 fps). */
const CAPTURE_INTERVAL_MS = 66;
/** Target width of the JPEG sent to the server (height keeps aspect ratio). */
const CAPTURE_WIDTH = 480;
/** JPEG quality for outbound frames. */
const JPEG_QUALITY = 0.6;

const LOCAL_MIN_W = 100;
const LOCAL_MIN_H = 75;
const LOCAL_MAX_W_MOBILE = 180;
const LOCAL_MAX_H_MOBILE = 240;
const LOCAL_MAX_W_DESKTOP = 320;
const LOCAL_MAX_H_DESKTOP = 240;

const PIP_MIN_W = 200;
const PIP_MIN_H = 150;
const PIP_MAX_W = 480;
const PIP_MAX_H = 360;
const PIP_DEFAULT_W = 280;
const PIP_DEFAULT_H = 210;

// ─── Types ────────────────────────────────────────────────────────────────────

export interface VideoCallingProps {
	isOpen: boolean;
	localStream: MediaStream | null;
	remoteStream: MediaStream | undefined;
	remoteName: string;
	remoteAvatar: string | null;
	isConnecting: boolean;
	onEndCall: () => void;
	/** Forwarded to MediaControls — called when user switches mic device */
	onMicDeviceChange?: (deviceId: string) => void;
	/** Forwarded to MediaControls — called when user switches camera device */
	onCamDeviceChange?: (deviceId: string) => void;
	/** Notified whenever the local mic enabled state changes */
	onMicEnabledChange?: (enabled: boolean) => void;
	/** Notified whenever the local cam enabled state changes */
	onCamEnabledChange?: (enabled: boolean) => void;
	/** Remote peer's mic/cam enabled state (received via data channel) */
	remoteMediaState?: { micEnabled: boolean; camEnabled: boolean };
	/** Called when a new speech-to-text transcript arrives from Deepgram. */
	onSpeechTranscript?: TranscriptCallback;
	/** Called when a new sign language transcript arrives from VSL. */
	onSignLanguageTranscript?: (word: VSLWord) => void;
	/** Latest speech or sign transcript from the remote peer (received via data channel). */
	remoteTranscript?:
		| { type: 'speech'; data: DeepgramTranscript }
		| { type: 'sign'; data: VSLWord }
		| null;
}

type Corner = 'top-right' | 'top-left' | 'bottom-right' | 'bottom-left';

// ─── Helpers ──────────────────────────────────────────────────────────────────

function getCornerPosition(
	corner: Corner,
	containerW: number,
	containerH: number,
	localW: number,
	localH: number
) {
	const bottomOffset = 120; // space for bottom controls
	switch (corner) {
		case 'top-left':
			return { x: CORNER_MARGIN, y: CORNER_MARGIN + 56 };
		case 'top-right':
			return {
				x: containerW - localW - CORNER_MARGIN,
				y: CORNER_MARGIN + 56,
			};
		case 'bottom-left':
			return {
				x: CORNER_MARGIN,
				y: containerH - localH - CORNER_MARGIN - bottomOffset,
			};
		case 'bottom-right':
			return {
				x: containerW - localW - CORNER_MARGIN,
				y: containerH - localH - CORNER_MARGIN - bottomOffset,
			};
	}
}

function findNearestCorner(
	x: number,
	y: number,
	containerW: number,
	containerH: number,
	localW: number,
	localH: number
): Corner {
	const centerX = x + localW / 2;
	const centerY = y + localH / 2;
	const midX = containerW / 2;
	const midY = containerH / 2;

	if (centerX < midX) {
		return centerY < midY ? 'top-left' : 'bottom-left';
	} else {
		return centerY < midY ? 'top-right' : 'bottom-right';
	}
}

// ─── Component ────────────────────────────────────────────────────────────────

export function VideoCalling({
	isOpen,
	localStream,
	remoteStream,
	remoteName,
	remoteAvatar,
	isConnecting,
	onEndCall,
	onMicDeviceChange,
	onCamDeviceChange,
	onMicEnabledChange,
	onCamEnabledChange,
	remoteMediaState,
	onSpeechTranscript,
	onSignLanguageTranscript,
	remoteTranscript,
}: VideoCallingProps) {
	const { isMobile } = useBreakpoint();
	const { config } = useCallingConfig();

	// ── Subtitle transcript handler ───────────────────────────────────────
	const [subtitleEntries, setSubtitleEntries] = useState<SubtitleEntry[]>([]);
	const handlerRef = useRef(
		createTranscriptHandler({ maxLines: 4 }, setSubtitleEntries)
	);

	// Intercept local STT — push to subtitle handler AND forward to parent
	const handleLocalTranscript = useCallback(
		(transcript: DeepgramTranscript) => {
			if (config.previewSubtitleEnabled) {
				handlerRef.current.pushSTT(transcript, 'local');
			}
			onSpeechTranscript?.(transcript);
		},
		[config.previewSubtitleEnabled, onSpeechTranscript]
	);

	// ── Speech-to-Text (Deepgram) ─────────────────────────────────────────
	const { status: sttStatus } = useDeepgramSTT({
		stream: localStream,
		enabled: isOpen && config.speechToTextEnabled,
		onTranscript: handleLocalTranscript,
		language: 'vi',
		model: 'nova-3',
	});

	// ── Remote transcript (received via data channel) ─────────────────────
	useEffect(() => {
		if (!remoteTranscript) return;

		if (remoteTranscript.type === 'speech') {
			handlerRef.current.pushSTT(remoteTranscript.data, 'remote');
		} else if (remoteTranscript.type === 'sign') {
			handlerRef.current.pushSignLanguage?.(
				remoteTranscript.data.word,
				'remote'
			);
		} else {
			console.warn('Unknown remote transcript type:', remoteTranscript);
		}
	}, [remoteTranscript]);

	// Clear subtitles when the call closes
	useEffect(() => {
		if (!isOpen) {
			handlerRef.current.clear();
		}
	}, [isOpen]);

	// ── VSL AI sign-language recognition ──────────────────────────────────
	// Intercept local Sign Language — push to subtitle handler AND forward to parent
	const handleLocalSignLanguage = useCallback(
		(word: VSLWord) => {
			if (config.previewSubtitleEnabled) {
				handlerRef.current.pushSignLanguage?.(word.word, 'local');
			}
			onSignLanguageTranscript?.(word);
		},
		[config.previewSubtitleEnabled, onSignLanguageTranscript]
	);
	const { status: vslStatus, sendFrame } = useVSLFrames({
		enabled: isOpen && config.landmarkDetectionEnabled,
		onWord: handleLocalSignLanguage,
		onError: (msg) => console.error('[VSL] Error:', msg),
	});
	// ── Holistic camera — preview overlay ONLY (client-side, purely visual) ──
	// Recognition runs server-side via useVSLFrames; the browser MediaPipe Tasks
	// landmarks are NOT fed to the model (that caused the train/serve skew).
	const {
		status: holisticStatus,
		detect,
		drawOnCanvas,
	} = useHolisticCamera({
		// Load WASM + model only when the preview overlay is wanted.
		enabled: isOpen && config.landmarkPreviewEnabled,
		includesHand: true,
		includesPose: true,
	});
	const defaultLocalW = isMobile ? LOCAL_W_MOBILE : LOCAL_W_DESKTOP;
	const defaultLocalH = isMobile ? LOCAL_H_MOBILE : LOCAL_H_DESKTOP;
	const localMaxW = isMobile ? LOCAL_MAX_W_MOBILE : LOCAL_MAX_W_DESKTOP;
	const localMaxH = isMobile ? LOCAL_MAX_H_MOBILE : LOCAL_MAX_H_DESKTOP;

	// ── State ──────────────────────────────────────────────────────────────
	const [isPreviewVisible, setIsPreviewVisible] = useState(true);
	const [isPiP, setIsPiP] = useState(false);
	const [isSettingsOpen, setIsSettingsOpen] = useState(false);

	// Local video (draggable, snaps to corner, resizable)
	const [localVideoPos, setLocalVideoPos] = useState({ x: 0, y: 0 });
	const [localSize, setLocalSize] = useState({
		w: defaultLocalW,
		h: defaultLocalH,
	});
	const localW = localSize.w;
	const localH = localSize.h;
	const [isSnapping, setIsSnapping] = useState(false);
	const [localPosInitialized, setLocalPosInitialized] = useState(false);

	// PiP position & size
	const [pipPos, setPipPos] = useState({ x: 20, y: 20 });
	const [pipSize, setPipSize] = useState({
		w: PIP_DEFAULT_W,
		h: PIP_DEFAULT_H,
	});

	// ── Refs ───────────────────────────────────────────────────────────────
	const localVideoRef = useRef<HTMLVideoElement>(null);
	const remoteVideoRef = useRef<HTMLVideoElement>(null);
	const landmarkPreviewCanvasRef = useRef<HTMLCanvasElement>(null);
	const rafRef = useRef<number | null>(null);
	const fpsRef = useRef({ lastTime: 0, frames: 0, fps: 0 });
	// Stores the last detection result so we can draw every RAF tick
	// even when we skip inference on intermediate frames.
	const lastResultRef = useRef<
		import('@/hooks/useHolisticCamera').LightLandmarkerResult | null
	>(null);
	const inferFrameCountRef = useRef(0);
	// Run detect() every INFER_EVERY frames (draw every frame for smoothness)
	const INFER_EVERY = 2;
	// Off-screen canvas for capturing/downscaling JPEG frames sent to the server.
	const captureCanvasRef = useRef<HTMLCanvasElement | null>(null);
	// Throttle timestamp (ms) for outbound recognition frames.
	const lastSentRef = useRef(0);

	// Drag state for local preview
	const isDraggingLocal = useRef(false);
	const dragOffset = useRef({ x: 0, y: 0 });

	// Drag state for PiP
	const isDraggingPiP = useRef(false);
	const pipDragOffset = useRef({ x: 0, y: 0 });
	const pipClickStart = useRef({ x: 0, y: 0 });

	// Resize state for PiP
	const isResizingPiP = useRef(false);
	const resizeStart = useRef({
		x: 0,
		y: 0,
		w: 0,
		h: 0,
		posX: 0,
		onRight: false,
	});

	// Resize state for local preview
	const isResizingLocal = useRef(false);
	const localResizeStart = useRef({
		x: 0,
		y: 0,
		w: 0,
		h: 0,
		posX: 0,
		onRight: false,
	});

	// ── Place local video in top-right (render-time derivation) ──────────
	const [prevOpenPiP, setPrevOpenPiP] = useState({ isOpen, isPiP });
	if (prevOpenPiP.isOpen !== isOpen || prevOpenPiP.isPiP !== isPiP) {
		setPrevOpenPiP({ isOpen, isPiP });
		if (isOpen && !isPiP && typeof window !== 'undefined') {
			const w = window.innerWidth;
			const h = window.innerHeight;
			setLocalVideoPos(getCornerPosition('top-right', w, h, localW, localH));
			setLocalPosInitialized(true);
		}
	}
	if (
		isOpen &&
		!isPiP &&
		!localPosInitialized &&
		typeof window !== 'undefined'
	) {
		const w = window.innerWidth;
		const h = window.innerHeight;
		setLocalVideoPos(getCornerPosition('top-right', w, h, localW, localH));
		setLocalPosInitialized(true);
	}

	// ── Attach streams to video elements ──────────────────────────────────
	useEffect(() => {
		if (localVideoRef.current && localStream) {
			localVideoRef.current.srcObject = localStream;
		}
	}, [localStream, isPreviewVisible, isPiP]);

	useEffect(() => {
		if (remoteVideoRef.current && remoteStream) {
			remoteVideoRef.current.srcObject = remoteStream;
		}
	}, [remoteStream, isPiP]);

	// ── Recognition + preview loop ─────────────────────────────────────────
	// Recognition: send downscaled JPEG frames to the server, which runs the SAME
	// MediaPipe Holistic as training (no browser-extractor skew). Preview overlay:
	// client-side Tasks landmarks, purely visual, independent of recognition.
	useEffect(() => {
		if (rafRef.current !== null) {
			cancelAnimationFrame(rafRef.current);
			rafRef.current = null;
		}

		const recognitionOn =
			config.landmarkDetectionEnabled && vslStatus === 'ready';
		const previewOn =
			config.landmarkPreviewEnabled && holisticStatus === 'ready';
		const shouldRun =
			isOpen && !isPiP && isPreviewVisible && (recognitionOn || previewOn);

		if (!shouldRun) return;

		const loop = () => {
			const video = localVideoRef.current;
			if (video && video.readyState >= 2) {
				const ts = performance.now();

				// ── Recognition: throttled JPEG frame → server (/ws/vsl) ──
				if (
					recognitionOn &&
					ts - lastSentRef.current >= CAPTURE_INTERVAL_MS &&
					video.videoWidth > 0
				) {
					lastSentRef.current = ts;
					let canvas = captureCanvasRef.current;
					if (!canvas) {
						canvas = document.createElement('canvas');
						captureCanvasRef.current = canvas;
					}
					const cw = CAPTURE_WIDTH;
					const ch = Math.round(
						(video.videoHeight / video.videoWidth) * cw
					);
					if (canvas.width !== cw) canvas.width = cw;
					if (canvas.height !== ch) canvas.height = ch;
					const cctx = canvas.getContext('2d');
					if (cctx) {
						cctx.drawImage(video, 0, 0, cw, ch);
						canvas.toBlob(
							(blob) => {
								if (blob) sendFrame(blob);
							},
							'image/jpeg',
							JPEG_QUALITY
						);
					}
				}

				// ── Preview overlay: client-side Tasks landmarks (visual only) ──
				if (previewOn) {
					inferFrameCountRef.current++;
					if (inferFrameCountRef.current >= INFER_EVERY) {
						inferFrameCountRef.current = 0;
						const result = detect(video, ts);
						if (result) lastResultRef.current = result;
					}

					const preview = landmarkPreviewCanvasRef.current;
					const cachedResult = lastResultRef.current;
					if (preview && cachedResult) {
						const w = video.videoWidth || preview.offsetWidth;
						const h = video.videoHeight || preview.offsetHeight;
						if (preview.width !== w) preview.width = w;
						if (preview.height !== h) preview.height = h;
						drawOnCanvas(cachedResult, preview);

						// ── FPS counter ──────────────────────────────
						const fpsState = fpsRef.current;
						fpsState.frames++;
						const elapsed = ts - fpsState.lastTime;
						if (elapsed >= 500) {
							fpsState.fps = Math.round((fpsState.frames * 1000) / elapsed);
							fpsState.frames = 0;
							fpsState.lastTime = ts;
						}
						const ctx = preview.getContext('2d');
						if (ctx) {
							const label = `${fpsState.fps} FPS`;
							ctx.font = 'bold 50px monospace';
							const textW = ctx.measureText(label).width;
							ctx.fillStyle = 'rgba(0,0,0,0.45)';
							ctx.fillRect(6, 6, textW + 10, 42);
							ctx.fillStyle = '#00FF88';
							ctx.fillText(label, 20, 42);
						}
						// ─────────────────────────────────────────────
					}
				}
			}
			rafRef.current = requestAnimationFrame(loop);
		};

		rafRef.current = requestAnimationFrame(loop);

		return () => {
			if (rafRef.current !== null) {
				cancelAnimationFrame(rafRef.current);
				rafRef.current = null;
			}
		};
	}, [
		config.landmarkDetectionEnabled,
		config.landmarkPreviewEnabled,
		holisticStatus,
		vslStatus,
		isOpen,
		isPiP,
		isPreviewVisible,
		detect,
		drawOnCanvas,
		sendFrame,
	]);

	// ── Track toggles (driven by MediaControls callbacks) ────────────────
	const handleMicEnabledChange = useCallback(
		(enabled: boolean) => {
			if (!localStream) return;
			localStream.getAudioTracks().forEach((t) => {
				t.enabled = enabled;
			});
			onMicEnabledChange?.(enabled);
		},
		[localStream, onMicEnabledChange]
	);

	const handleCamEnabledChange = useCallback(
		(enabled: boolean) => {
			if (!localStream) return;
			localStream.getVideoTracks().forEach((t) => {
				t.enabled = enabled;
			});
			onCamEnabledChange?.(enabled);
		},
		[localStream, onCamEnabledChange]
	);

	// ── Local video drag (pointer events) ─────────────────────────────────
	const handleLocalPointerDown = useCallback(
		(e: React.PointerEvent) => {
			if (isResizingLocal.current) return;
			e.preventDefault();
			e.stopPropagation();
			isDraggingLocal.current = true;
			setIsSnapping(false);
			dragOffset.current = {
				x: e.clientX - localVideoPos.x,
				y: e.clientY - localVideoPos.y,
			};
			(e.target as HTMLElement).setPointerCapture(e.pointerId);
		},
		[localVideoPos]
	);

	const handleLocalPointerMove = useCallback((e: React.PointerEvent) => {
		if (isResizingLocal.current || !isDraggingLocal.current) return;
		setLocalVideoPos({
			x: e.clientX - dragOffset.current.x,
			y: e.clientY - dragOffset.current.y,
		});
	}, []);

	const handleLocalPointerUp = useCallback(() => {
		if (!isDraggingLocal.current) return;
		isDraggingLocal.current = false;

		const cw = window.innerWidth;
		const ch = window.innerHeight;
		const nearest = findNearestCorner(
			localVideoPos.x,
			localVideoPos.y,
			cw,
			ch,
			localW,
			localH
		);
		const snapPos = getCornerPosition(nearest, cw, ch, localW, localH);

		setIsSnapping(true);
		setLocalVideoPos(snapPos);
	}, [localVideoPos, localW, localH]);

	// ── Local preview resize ──────────────────────────────────────────
	const handleLocalResizePointerDown = useCallback(
		(e: React.PointerEvent) => {
			e.preventDefault();
			e.stopPropagation();
			isResizingLocal.current = true;
			const onRight = localVideoPos.x + localSize.w / 2 > window.innerWidth / 2;
			localResizeStart.current = {
				x: e.clientX,
				y: e.clientY,
				w: localSize.w,
				h: localSize.h,
				posX: localVideoPos.x,
				onRight,
			};
			(e.target as HTMLElement).setPointerCapture(e.pointerId);
		},
		[localSize, localVideoPos]
	);

	const handleLocalResizePointerMove = useCallback(
		(e: React.PointerEvent) => {
			if (!isResizingLocal.current) return;
			const dx = e.clientX - localResizeStart.current.x;
			const dh = e.clientY - localResizeStart.current.y;
			const { onRight, w: sw, posX: spx } = localResizeStart.current;
			const newH = Math.max(
				LOCAL_MIN_H,
				Math.min(localMaxH, localResizeStart.current.h + dh)
			);
			if (onRight) {
				// Handle on left → drag left to grow
				const newW = Math.max(LOCAL_MIN_W, Math.min(localMaxW, sw - dx));
				setLocalSize({ w: newW, h: newH });
				setLocalVideoPos((prev) => ({ ...prev, x: spx + (sw - newW) }));
			} else {
				// Handle on right → drag right to grow
				setLocalSize({
					w: Math.max(LOCAL_MIN_W, Math.min(localMaxW, sw + dx)),
					h: newH,
				});
			}
		},
		[localMaxW, localMaxH]
	);

	const handleLocalResizePointerUp = useCallback(() => {
		if (!isResizingLocal.current) return;
		isResizingLocal.current = false;
		// Re-snap to nearest corner after resize
		setLocalVideoPos((prev) => {
			const cw = window.innerWidth;
			const ch = window.innerHeight;
			const nearest = findNearestCorner(
				prev.x,
				prev.y,
				cw,
				ch,
				localSize.w,
				localSize.h
			);
			return getCornerPosition(nearest, cw, ch, localSize.w, localSize.h);
		});
	}, [localSize]);

	// ── PiP drag ──────────────────────────────────────────────────────────
	const handlePiPPointerDown = useCallback(
		(e: React.PointerEvent) => {
			if (isResizingPiP.current) return;
			e.preventDefault();
			isDraggingPiP.current = true;
			pipClickStart.current = { x: e.clientX, y: e.clientY };
			pipDragOffset.current = {
				x: e.clientX - pipPos.x,
				y: e.clientY - pipPos.y,
			};
			(e.target as HTMLElement).setPointerCapture(e.pointerId);
		},
		[pipPos]
	);

	const handlePiPPointerMove = useCallback(
		(e: React.PointerEvent) => {
			if (!isDraggingPiP.current) return;
			setPipPos({
				x: Math.max(
					0,
					Math.min(
						window.innerWidth - pipSize.w,
						e.clientX - pipDragOffset.current.x
					)
				),
				y: Math.max(
					0,
					Math.min(
						window.innerHeight - pipSize.h,
						e.clientY - pipDragOffset.current.y
					)
				),
			});
		},
		[pipSize]
	);

	const handlePiPPointerUp = useCallback((e: React.PointerEvent) => {
		isDraggingPiP.current = false;
		const dx = Math.abs(e.clientX - pipClickStart.current.x);
		const dy = Math.abs(e.clientY - pipClickStart.current.y);
		// If barely moved, treat as click → return to full-screen
		if (dx < 5 && dy < 5) {
			setIsPiP(false);
		}
	}, []);

	// ── PiP resize ────────────────────────────────────────────────────────
	const handleResizePointerDown = useCallback(
		(e: React.PointerEvent) => {
			e.preventDefault();
			e.stopPropagation();
			isResizingPiP.current = true;
			const onRight = pipPos.x + pipSize.w / 2 > window.innerWidth / 2;
			resizeStart.current = {
				x: e.clientX,
				y: e.clientY,
				w: pipSize.w,
				h: pipSize.h,
				posX: pipPos.x,
				onRight,
			};
			(e.target as HTMLElement).setPointerCapture(e.pointerId);
		},
		[pipSize, pipPos]
	);

	const handleResizePointerMove = useCallback((e: React.PointerEvent) => {
		if (!isResizingPiP.current) return;
		const dx = e.clientX - resizeStart.current.x;
		const dh = e.clientY - resizeStart.current.y;
		const { onRight, w: sw, posX: spx } = resizeStart.current;
		const newH = Math.max(
			PIP_MIN_H,
			Math.min(PIP_MAX_H, resizeStart.current.h + dh)
		);
		if (onRight) {
			// Handle on left → drag left to grow
			const newW = Math.max(PIP_MIN_W, Math.min(PIP_MAX_W, sw - dx));
			setPipSize({ w: newW, h: newH });
			setPipPos((prev) => ({ ...prev, x: spx + (sw - newW) }));
		} else {
			// Handle on right → drag right to grow
			setPipSize({
				w: Math.max(PIP_MIN_W, Math.min(PIP_MAX_W, sw + dx)),
				h: newH,
			});
		}
	}, []);

	const handleResizePointerUp = useCallback(() => {
		isResizingPiP.current = false;
	}, []);

	// ── Reposition on window resize ──────────────────────────────────────
	useEffect(() => {
		if (!isOpen) return;

		const onResize = () => {
			const vw = window.innerWidth;
			const vh = window.innerHeight;

			if (!isPiP) {
				// Snap local preview back to nearest corner
				setLocalVideoPos((prev) => {
					const nearest = findNearestCorner(
						prev.x,
						prev.y,
						vw,
						vh,
						localW,
						localH
					);
					return getCornerPosition(nearest, vw, vh, localW, localH);
				});
			} else {
				// Keep PiP within viewport bounds
				setPipPos((prev) => ({
					x: Math.max(0, Math.min(prev.x, vw - pipSize.w)),
					y: Math.max(0, Math.min(prev.y, vh - pipSize.h)),
				}));
			}
		};

		window.addEventListener('resize', onResize);
		return () => window.removeEventListener('resize', onResize);
	}, [isOpen, isPiP, localW, localH, pipSize.w, pipSize.h]);

	// ── Reset on close (render-time derivation) ──────────────────────────
	const [prevIsOpen, setPrevIsOpen] = useState(isOpen);
	if (prevIsOpen !== isOpen) {
		setPrevIsOpen(isOpen);
		if (!isOpen) {
			setIsPreviewVisible(true);
			setIsPiP(false);
			setLocalPosInitialized(false);
			setLocalSize({ w: defaultLocalW, h: defaultLocalH });
		}
	}

	// ── Guard ─────────────────────────────────────────────────────────────
	if (!isOpen || typeof document === 'undefined') return null;

	// ─────────────────────────────────────────────────────────────────────
	// PiP view
	// ─────────────────────────────────────────────────────────────────────
	if (isPiP) {
		return createPortal(
			<div
				style={{
					position: 'fixed',
					left: pipPos.x,
					top: pipPos.y,
					width: pipSize.w,
					height: pipSize.h,
					zIndex: 9999,
					touchAction: 'none',
				}}
				className="rounded-xl overflow-hidden shadow-2xl border border-white/20 bg-black select-none"
				onPointerDown={handlePiPPointerDown}
				onPointerMove={handlePiPPointerMove}
				onPointerUp={handlePiPPointerUp}
			>
				{/* Video or avatar */}
				{remoteStream ? (
					<video
						ref={remoteVideoRef}
						autoPlay
						playsInline
						className="w-full h-full object-cover pointer-events-none"
					/>
				) : (
					<div className="w-full h-full flex items-center justify-center bg-linear-to-br from-slate-900 to-indigo-900 pointer-events-none">
						<AvatarFrame
							avatarUrl={remoteAvatar}
							frameWidth={12}
							username={remoteName}
						/>
					</div>
				)}

				{/* Volume meter — bottom-left, full width = half of PiP */}
				{localStream && (
					<div
						className="absolute left-2 flex flex-col items-start gap-1 pointer-events-none"
						style={{ bottom: 30, zIndex: 2 }}
					>
						{/* STT status dot (compact for PiP) */}
						{config.speechToTextEnabled && (
							<div className="flex items-center gap-1">
								<SpeechToTextSVG
									className={`w-3 h-3 ${
										sttStatus === 'connected'
											? 'text-green-400'
											: 'text-yellow-400'
									}`}
								/>
							</div>
						)}
						{/* Sign language status dot (compact for PiP) */}
						{config.landmarkDetectionEnabled && (
							<div className="flex items-center gap-1">
								<SignLanguageSVG
									className={`w-3 h-3 ${
										vslStatus === 'ready'
											? 'text-green-400'
											: vslStatus === 'connected' || vslStatus === 'connecting'
												? 'text-yellow-400'
												: 'text-red-400'
									}`}
								/>
							</div>
						)}
						<VolumeMeter
							stream={localStream}
							className="rounded"
							style={{
								width: Math.floor(pipSize.w / 2),
								height: 6,
							}}
						/>
					</div>
				)}

				{/* Name badge */}
				<div className="absolute bottom-2 left-2 px-2 py-0.5 rounded bg-black/50 text-white text-[10px] pointer-events-none">
					{remoteName}
				</div>

				{/* Remote mute indicators (PiP) */}
				{(!remoteMediaState?.micEnabled || !remoteMediaState?.camEnabled) && (
					<div className="absolute top-2 right-2 flex gap-1 pointer-events-none">
						{!remoteMediaState?.micEnabled && (
							<span className="flex items-center justify-center w-5 h-5 rounded-full bg-red-500/80">
								<MicrophoneOffSVG className="w-3 h-3 text-white" />
							</span>
						)}
						{!remoteMediaState?.camEnabled && (
							<span className="flex items-center justify-center w-5 h-5 rounded-full bg-red-500/80">
								<VideoOffSVG className="w-3 h-3 text-white" />
							</span>
						)}
					</div>
				)}

				{/* Resize handle — opposite side from screen edge */}
				{(() => {
					const onRight = pipPos.x + pipSize.w / 2 > window.innerWidth / 2;
					return (
						<div
							className={`absolute bottom-0 w-6 h-6 ${onRight ? 'left-0 cursor-sw-resize' : 'right-0 cursor-se-resize'}`}
							onPointerDown={handleResizePointerDown}
							onPointerMove={handleResizePointerMove}
							onPointerUp={handleResizePointerUp}
						>
							<ResizeHandleSVG
								direction={onRight ? 'left' : 'right'}
								className="w-full h-full text-white/40"
							/>
						</div>
					);
				})()}
			</div>,
			document.body
		);
	}

	// ─────────────────────────────────────────────────────────────────────
	// Full-screen view
	// ─────────────────────────────────────────────────────────────────────
	return (
		<>
			{createPortal(
				<div className="fixed inset-0 z-9998 bg-black flex flex-col select-none">
					{/* ── Remote video / connecting placeholder ── */}
					<div className="relative flex-1 overflow-hidden">
						{isConnecting || !remoteStream ? (
							<div className="w-full h-full flex flex-col items-center justify-center bg-linear-to-br from-slate-900 via-indigo-950 to-purple-950">
								<div className="relative flex items-center justify-center">
									<span className="absolute inline-flex h-28 w-28 rounded-full bg-indigo-500 opacity-20 animate-ping" />
									<span className="absolute inline-flex h-24 w-24 rounded-full bg-indigo-400 opacity-15 animate-ping [animation-delay:0.3s]" />
									<AvatarFrame
										avatarUrl={remoteAvatar}
										frameWidth={24}
										username={remoteName}
										className="ring-2 ring-indigo-400 ring-offset-2 ring-offset-slate-900"
									/>
								</div>
								<p className="mt-6 text-white text-lg font-semibold">
									{remoteName}
								</p>
								<p className="mt-1 text-indigo-300 text-sm">
									Đang kết nối
									<span className="animate-pulse">…</span>
								</p>
							</div>
						) : (
							<video
								ref={remoteVideoRef}
								autoPlay
								playsInline
								className={`w-full h-full ${isMobile ? 'object-cover' : 'object-contain'} bg-black`}
							/>
						)}

						{/* ── Top bar ── */}
						<div className="absolute top-0 left-0 right-0 p-4 flex items-center justify-between bg-linear-to-b from-black/60 to-transparent">
							<div className="flex flex-col gap-2">
								<button
									onClick={() => setIsPiP(true)}
									className="w-10 h-10 rounded-full bg-black/40 backdrop-blur-sm flex items-center justify-center hover:bg-black/60 transition"
									aria-label="Picture in Picture"
								>
									<BackSVG className="w-5 h-5 text-white" />
								</button>

								{/* Remote mute/cam-off badges */}
								{!remoteMediaState?.micEnabled && (
									<span
										className="flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-red-500/80 text-white text-[10px]"
										title={`${remoteName} muted their mic`}
									>
										<MicrophoneOffSVG className="w-3 h-3" />
										<span className="hidden sm:inline">Đang tắt micro</span>
									</span>
								)}
								{!remoteMediaState?.camEnabled && (
									<span
										className="flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-red-500/80 text-white text-[10px]"
										title={`${remoteName} turned off their camera`}
									>
										<VideoOffSVG className="w-3 h-3" />
										<span className="hidden sm:inline">Không có máy ảnh</span>
									</span>
								)}
							</div>

							<span className="text-white text-sm font-medium truncate max-w-[50%]">
								{remoteName}
							</span>

							{/* Spacer */}
							<div className="w-10" />
						</div>

						{/* ── Draggable local video preview ── */}
						{isPreviewVisible && localStream && (
							<div
								style={{
									position: 'absolute',
									left: localVideoPos.x,
									top: localVideoPos.y,
									width: localW,
									height: localH,
									transition: isSnapping
										? 'left 0.3s ease, top 0.3s ease'
										: 'none',
									touchAction: 'none',
								}}
								className="rounded-xl overflow-hidden shadow-lg border-2 border-white/20 cursor-grab active:cursor-grabbing z-10"
								onPointerDown={handleLocalPointerDown}
								onPointerMove={handleLocalPointerMove}
								onPointerUp={handleLocalPointerUp}
							>
								<video
									ref={localVideoRef}
									autoPlay
									playsInline
									muted
									className="w-full h-full object-cover"
									style={{ transform: 'scaleX(-1)' }}
								/>{' '}
								{/* Resize handle — opposite side from screen edge */}
								{(() => {
									const onRight =
										localVideoPos.x + localW / 2 > window.innerWidth / 2;
									return (
										<div
											className={`absolute bottom-0 w-5 h-5 ${onRight ? 'left-0 cursor-sw-resize' : 'right-0 cursor-se-resize'}`}
											onPointerDown={handleLocalResizePointerDown}
											onPointerMove={handleLocalResizePointerMove}
											onPointerUp={handleLocalResizePointerUp}
										>
											<ResizeHandleSVG
												direction={onRight ? 'left' : 'right'}
												className="w-full h-full text-white/40"
											/>
										</div>
									);
								})()}
							</div>
						)}

						{/* Landmark skeleton preview — follows local preview, hidden when preview is hidden */}
						{isPreviewVisible &&
							localStream &&
							config.landmarkDetectionEnabled &&
							config.landmarkPreviewEnabled && (
								<div
									style={{
										position: 'absolute',
										left: localVideoPos.x,
										top: localVideoPos.y + localH + 8,
										width: localW,
										height: Math.round(localH * 0.75),
										transition: isSnapping
											? 'left 0.3s ease, top 0.3s ease'
											: 'none',
										zIndex: 10,
									}}
									className="rounded-xl overflow-hidden shadow-lg border-2 border-indigo-500/30 bg-black/80"
								>
									<canvas
										ref={landmarkPreviewCanvasRef}
										className="w-full h-full"
										style={{ transform: 'scaleX(-1)' }}
									/>
								</div>
							)}

						{/* ── Volume meter + STT badge ── bottom-left corner */}
						{localStream && (
							<div
								className="absolute bottom-4 left-4 flex flex-col items-start gap-1.5 pointer-events-none"
								style={{ zIndex: 10 }}
							>
								{/* STT status badge */}
								{config.speechToTextEnabled && <STTBadge status={sttStatus} />}
								{/* Sign language status badge */}
								{config.landmarkDetectionEnabled && (
									<SignBadge status={vslStatus} />
								)}
								<VolumeMeter
									stream={localStream}
									className="rounded"
									style={{ width: 120, height: 12 }}
								/>
							</div>
						)}

						{/* ── Subtitle overlay ── */}
						<SubtitleOverlay
							entries={subtitleEntries}
							maxLines={4}
							showLocalPrefix={config.previewSubtitleEnabled}
						/>
					</div>

					{/* ── Bottom controls ── */}
					<div className="bg-linear-to-t from-black/80 via-black/60 to-transparent px-4 pb-8 pt-4">
						<div className="flex items-center justify-center gap-4 sm:gap-6">
							{/* Mic & Camera controls (device selector + toggle) */}
							<MediaControls
								isOpen={isOpen}
								onMicDeviceChange={onMicDeviceChange}
								onCamDeviceChange={onCamDeviceChange}
								onMicEnabledChange={handleMicEnabledChange}
								onCamEnabledChange={handleCamEnabledChange}
							/>

							{/* End call */}
							<div className="flex flex-col items-center gap-1">
								<button
									onClick={onEndCall}
									className="w-14 h-14 sm:w-16 sm:h-16 rounded-full bg-red-500 hover:bg-red-400 active:scale-95 transition-all duration-150 flex items-center justify-center shadow-lg shadow-red-900/40"
									aria-label="End call"
								>
									<RejectCallSVG className="w-7 h-7 text-white" />
								</button>
								<span className="text-[10px] text-gray-300">
									Kết thúc cuộc gọi
								</span>
							</div>

							{/* Toggle preview */}
							<ControlButton
								active={isPreviewVisible}
								label={isPreviewVisible ? 'Preview' : 'Hidden'}
								ariaLabel={isPreviewVisible ? 'Hide preview' : 'Show preview'}
								onClick={() => setIsPreviewVisible((p) => !p)}
								icon={
									<EyeSVG
										open={isPreviewVisible}
										className="w-6 h-6 text-white"
									/>
								}
							/>

							{/* More options */}
							<ControlButton
								active
								label="More"
								ariaLabel="More options"
								onClick={() => setIsSettingsOpen(true)}
								icon={<DotsVerticalSVG className="w-6 h-6 text-white" />}
							/>
						</div>
					</div>
				</div>,
				document.body
			)}

			<CallingSettingsModal
				isOpen={isSettingsOpen}
				onClose={() => setIsSettingsOpen(false)}
			/>
		</>
	);
}

// ─── STTBadge sub-component ──────────────────────────────────────────────────

/**
 * Small floating badge displayed above the VolumeMeter.
 * Yellow while Deepgram is connecting, green once the WebSocket is open.
 */
function STTBadge({ status }: { status: STTStatus }) {
	const isConnected = status === 'connected';
	return (
		<div
			className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full backdrop-blur-sm bg-black/50 transition-colors duration-300 ${
				isConnected ? 'text-green-400' : 'text-yellow-400'
			}`}
		>
			<SpeechToTextSVG className="w-3.5 h-3.5 shrink-0" />
			<span className="text-[10px] font-medium leading-none whitespace-nowrap">
				Giọng nói thành văn bản
			</span>
			{/* Pulse dot — yellow = connecting, green = live */}
			<span
				className={`w-1.5 h-1.5 rounded-full shrink-0 ${
					isConnected ? 'bg-green-400' : 'bg-yellow-400 animate-pulse'
				}`}
			/>
		</div>
	);
}

// ─── VolumeMeter sub-component ───────────────────────────────────────────────

// ─── SignBadge sub-component ─────────────────────────────────────────────────

function SignBadge({ status }: { status: VSLStatus }) {
	const isReady = status === 'ready';
	const isActive = status === 'connected' || status === 'connecting';
	return (
		<div
			className={`flex items-center gap-1.5 px-2 py-0.5 rounded-full backdrop-blur-sm bg-black/50 transition-colors duration-300 ${
				isReady
					? 'text-green-400'
					: isActive
						? 'text-yellow-400'
						: 'text-red-400'
			}`}
		>
			<SignLanguageSVG className="w-3.5 h-3.5 shrink-0" />
			<span className="text-[10px] font-medium leading-none whitespace-nowrap">
				{Constants.VSL_STATUS_LABEL[status]}
			</span>
			{/* Pulse dot — green = ready, yellow = connecting/loading, red = idle */}
			<span
				className={`w-1.5 h-1.5 rounded-full shrink-0 ${
					isReady
						? 'bg-green-400'
						: isActive
							? 'bg-yellow-400 animate-pulse'
							: 'bg-red-400'
				}`}
			/>
		</div>
	);
}

// ─── VolumeMeter sub-component ───────────────────────────────────────────────

/**
 * Renders an audio-level bar chart directly onto a canvas with no React
 * re-renders per tick. Uses Web Audio API: AudioContext → AnalyserNode → RAF.
 */
function VolumeMeter({
	stream,
	barCount = 10,
	className,
	style,
}: {
	stream: MediaStream | null;
	barCount?: number;
	className?: string;
	style?: React.CSSProperties;
}) {
	const canvasRef = useRef<HTMLCanvasElement>(null);

	useEffect(() => {
		const canvas = canvasRef.current;
		if (!stream || !canvas) return;
		if (stream.getAudioTracks().length === 0) return;

		let audioCtx: AudioContext;
		try {
			audioCtx = new AudioContext();
		} catch {
			return;
		}

		const analyser = audioCtx.createAnalyser();
		analyser.fftSize = 256;
		const data = new Uint8Array(analyser.frequencyBinCount);

		let source: MediaStreamAudioSourceNode;
		try {
			source = audioCtx.createMediaStreamSource(stream);
		} catch {
			void audioCtx.close();
			return;
		}
		source.connect(analyser);

		const drawCtx = canvas.getContext('2d');
		let raf: number;

		const draw = () => {
			if (!drawCtx) return;
			analyser.getByteFrequencyData(data);
			const avg = data.reduce((acc, v) => acc + v, 0) / data.length / 64;
			const lit = Math.round(avg * barCount);

			const W = canvas.width;
			const H = canvas.height;
			const gap = 2;
			const barW = Math.max(1, (W - gap * (barCount - 1)) / barCount);

			drawCtx.clearRect(0, 0, W, H);
			for (let i = 0; i < barCount; i++) {
				const ratio = i / barCount;
				const activeColor =
					ratio < 0.6 ? '#22c55e' : ratio < 0.8 ? '#eab308' : '#ef4444';
				drawCtx.fillStyle = i < lit ? activeColor : 'rgba(255,255,255,0.15)';
				drawCtx.fillRect(Math.round(i * (barW + gap)), 0, Math.round(barW), H);
			}

			raf = requestAnimationFrame(draw);
		};

		raf = requestAnimationFrame(draw);

		return () => {
			cancelAnimationFrame(raf);
			source.disconnect();
			void audioCtx.close();
		};
	}, [stream, barCount]);

	if (!stream || stream.getAudioTracks().length === 0) return null;

	return (
		<canvas
			ref={canvasRef}
			width={200}
			height={20}
			className={className}
			style={style}
		/>
	);
}

// ─── ControlButton sub-component ─────────────────────────────────────────────

function ControlButton({
	active,
	label,
	ariaLabel,
	onClick,
	icon,
}: {
	active: boolean;
	label: string;
	ariaLabel: string;
	onClick: () => void;
	icon: React.ReactNode;
}) {
	return (
		<div className="flex flex-col items-center gap-1">
			<button
				onClick={onClick}
				className={`w-12 h-12 sm:w-14 sm:h-14 rounded-full flex items-center justify-center transition-all duration-150 active:scale-95 ${
					active
						? 'bg-white/20 backdrop-blur-sm hover:bg-white/30'
						: 'bg-red-500 hover:bg-red-400'
				}`}
				aria-label={ariaLabel}
			>
				{icon}
			</button>
			<span className="text-[10px] text-gray-300">{label}</span>
		</div>
	);
}
