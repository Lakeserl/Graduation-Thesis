'use client';

import { BackSVG } from '@/components/svg/BackSVG';
import { MicrophoneOffSVG } from '@/components/svg/MicrophoneOffSVG';
import { RejectCallSVG } from '@/components/svg/RejectCallSVG';
import { VideoOffSVG } from '@/components/svg/VideoOffSVG';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useCallback, useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { AvatarFrame } from '../../display/AvatarFrame';
import { MediaControls } from './MediaControls';

// ─── Constants ────────────────────────────────────────────────────────────────

const CORNER_MARGIN = 12;
const LOCAL_W_MOBILE = 120;
const LOCAL_H_MOBILE = 160;
const LOCAL_W_DESKTOP = 200;
const LOCAL_H_DESKTOP = 150;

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
}: VideoCallingProps) {
	const { isMobile } = useBreakpoint();
	const defaultLocalW = isMobile ? LOCAL_W_MOBILE : LOCAL_W_DESKTOP;
	const defaultLocalH = isMobile ? LOCAL_H_MOBILE : LOCAL_H_DESKTOP;
	const localMaxW = isMobile ? LOCAL_MAX_W_MOBILE : LOCAL_MAX_W_DESKTOP;
	const localMaxH = isMobile ? LOCAL_MAX_H_MOBILE : LOCAL_MAX_H_DESKTOP;

	// ── State ──────────────────────────────────────────────────────────────
	const [isPreviewVisible, setIsPreviewVisible] = useState(true);
	const [isPiP, setIsPiP] = useState(false);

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
							<svg viewBox="0 0 20 20" className="w-full h-full text-white/40">
								<path
									d={
										onRight
											? 'M6 6l8 8M3 6l11 11M0 6l14 14'
											: 'M14 6l-8 8M17 6l-11 11M20 6l-14 14'
									}
									stroke="currentColor"
									strokeWidth="1.5"
									fill="none"
								/>
							</svg>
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
	return createPortal(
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
							Connecting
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
								<span className="hidden sm:inline">Muted</span>
							</span>
						)}
						{!remoteMediaState?.camEnabled && (
							<span
								className="flex items-center gap-1 px-1.5 py-0.5 rounded-full bg-red-500/80 text-white text-[10px]"
								title={`${remoteName} turned off their camera`}
							>
								<VideoOffSVG className="w-3 h-3" />
								<span className="hidden sm:inline">No camera</span>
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
							transition: isSnapping ? 'left 0.3s ease, top 0.3s ease' : 'none',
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
						/>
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
									<svg
										viewBox="0 0 20 20"
										className="w-full h-full text-white/40"
									>
										<path
											d={
												onRight
													? 'M6 6l8 8M3 6l11 11M0 6l14 14'
													: 'M14 6l-8 8M17 6l-11 11M20 6l-14 14'
											}
											stroke="currentColor"
											strokeWidth="1.5"
											fill="none"
										/>
									</svg>
								</div>
							);
						})()}
					</div>
				)}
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
						<span className="text-[10px] text-gray-300">End</span>
					</div>

					{/* Toggle preview */}
					<ControlButton
						active={isPreviewVisible}
						label={isPreviewVisible ? 'Preview' : 'Hidden'}
						ariaLabel={isPreviewVisible ? 'Hide preview' : 'Show preview'}
						onClick={() => setIsPreviewVisible((p) => !p)}
						icon={
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className="w-6 h-6 text-white"
								fill="none"
								viewBox="0 0 24 24"
								stroke="currentColor"
							>
								{isPreviewVisible ? (
									<>
										<path
											strokeLinecap="round"
											strokeLinejoin="round"
											strokeWidth={2}
											d="M15 12a3 3 0 11-6 0 3 3 0 016 0z"
										/>
										<path
											strokeLinecap="round"
											strokeLinejoin="round"
											strokeWidth={2}
											d="M2.458 12C3.732 7.943 7.523 5 12 5c4.478 0 8.268 2.943 9.542 7-1.274 4.057-5.064 7-9.542 7-4.477 0-8.268-2.943-9.542-7z"
										/>
									</>
								) : (
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d="M13.875 18.825A10.05 10.05 0 0112 19c-4.478 0-8.268-2.943-9.543-7a9.97 9.97 0 011.563-3.029m5.858.908a3 3 0 114.243 4.243M9.878 9.878l4.242 4.242M9.878 9.878L6.59 6.59m7.532 7.532l3.29 3.29M3 3l18 18"
									/>
								)}
							</svg>
						}
					/>

					{/* More options (placeholder) */}
					<ControlButton
						active
						label="More"
						ariaLabel="More options"
						onClick={() => {}}
						icon={
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className="w-6 h-6 text-white"
								fill="currentColor"
								viewBox="0 0 24 24"
							>
								<circle cx="12" cy="5" r="2" />
								<circle cx="12" cy="12" r="2" />
								<circle cx="12" cy="19" r="2" />
							</svg>
						}
					/>
				</div>
			</div>
		</div>,
		document.body
	);
}

// ─── Sub-component ────────────────────────────────────────────────────────────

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
