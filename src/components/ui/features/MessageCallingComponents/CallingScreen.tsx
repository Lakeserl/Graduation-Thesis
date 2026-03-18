'use client';

import { EndCallSVG } from '@/components/svg/EndCallSVG';
import { MicrophoneOffSVG } from '@/components/svg/MicrophoneOffSVG';
import { MicrophoneSVG } from '@/components/svg/MicrophoneSVG';
import { SettingsSVG } from '@/components/svg/SettingsSVG';
import { VideoCallSVG } from '@/components/svg/VideoCallSVG';
import { VideoOffSVG } from '@/components/svg/VideoOffSVG';
import type { CallPeer } from '@/hooks/useCall';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { useCallback, useEffect, useRef, useState } from 'react';
import { AvatarFrame } from '../../display/AvatarFrame';
import { CallDeviceSettings } from './CallDeviceSettings';

// ─── Self-video corner positions ────────────────────────────────────────────

type Corner = 'top-left' | 'top-right' | 'bottom-left' | 'bottom-right';

const cornerClasses: Record<Corner, string> = {
	'top-left': 'top-3 left-3',
	'top-right': 'top-3 right-3',
	'bottom-left': 'bottom-20 left-3',
	'bottom-right': 'bottom-20 right-3',
};

// ─── Props ──────────────────────────────────────────────────────────────────

interface CallingScreenProps {
	remotePeer: CallPeer;
	localStream: MediaStream | null;
	remoteStream: MediaStream | null;
	isVideoEnabled: boolean;
	isAudioEnabled: boolean;
	callDurationSeconds: number;
	onToggleVideo: () => void;
	onToggleAudio: () => void;
	onHangUp: () => void;
	onSwitchCamera: (deviceId: string) => Promise<void>;
	onSwitchMicrophone: (deviceId: string) => Promise<void>;
}

export function CallingScreen({
	remotePeer,
	localStream,
	remoteStream,
	isVideoEnabled,
	isAudioEnabled,
	callDurationSeconds,
	onToggleVideo,
	onToggleAudio,
	onHangUp,
	onSwitchCamera,
	onSwitchMicrophone,
}: CallingScreenProps) {
	const { isMobile } = useBreakpoint();
	const [selfCorner, setSelfCorner] = useState<Corner>('bottom-right');
	const [selfHidden, setSelfHidden] = useState(false);
	const [showSettings, setShowSettings] = useState(false);

	const localVideoRef = useRef<HTMLVideoElement>(null);
	const remoteVideoRef = useRef<HTMLVideoElement>(null);

	// Attach streams to video elements
	useEffect(() => {
		if (localVideoRef.current && localStream) {
			localVideoRef.current.srcObject = localStream;
		}
	}, [localStream]);

	useEffect(() => {
		if (remoteVideoRef.current && remoteStream) {
			remoteVideoRef.current.srcObject = remoteStream;
		}
	}, [remoteStream]);

	// Cycle through corners
	const cycleSelfCorner = useCallback(() => {
		const corners: Corner[] = [
			'top-left',
			'top-right',
			'bottom-right',
			'bottom-left',
		];
		setSelfCorner((prev) => {
			const idx = corners.indexOf(prev);
			return corners[(idx + 1) % corners.length];
		});
	}, []);

	// Format duration
	const formatDuration = (seconds: number) => {
		const m = Math.floor(seconds / 60);
		const s = seconds % 60;
		return `${m.toString().padStart(2, '0')}:${s.toString().padStart(2, '0')}`;
	};

	const fullName = `${remotePeer.firstName} ${remotePeer.lastName}`.trim();

	return (
		<div className="fixed inset-0 z-50 bg-gray-900 flex flex-col">
			{/* ── Remote video (full screen) ─────────────────────────────── */}
			<div className="flex-1 relative overflow-hidden">
				{remoteStream ? (
					<video
						ref={remoteVideoRef}
						autoPlay
						playsInline
						className="absolute inset-0 w-full h-full object-cover"
					/>
				) : (
					<div className="absolute inset-0 flex items-center justify-center bg-linear-to-br from-gray-800 to-gray-900">
						<div className="flex flex-col items-center gap-4">
							<AvatarFrame
								avatarUrl={remotePeer.avatar}
								frameWidth={24}
								username={remotePeer.firstName}
							/>
							<span className="text-white text-lg font-medium">
								{fullName}
							</span>
							<span className="text-gray-400 text-sm">Connecting...</span>
						</div>
					</div>
				)}

				{/* Duration indicator */}
				<div className="absolute top-4 left-1/2 -translate-x-1/2 bg-black/50 backdrop-blur-sm text-white text-sm px-4 py-1.5 rounded-full">
					{formatDuration(callDurationSeconds)}
				</div>

				{/* ── Self-video (picture-in-picture) ────────────────────── */}
				{!selfHidden && localStream && (
					<div
						className={`absolute ${cornerClasses[selfCorner]} z-10 transition-all duration-300`}
					>
						<div className="relative group">
							<video
								ref={localVideoRef}
								autoPlay
								playsInline
								muted
								className="w-28 h-40 sm:w-36 sm:h-48 rounded-xl object-cover shadow-lg border-2 border-white/20"
							/>
							{/* Corner cycle + hide buttons */}
							<div className="absolute top-1 right-1 flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity">
								<button
									onClick={cycleSelfCorner}
									className="bg-black/60 text-white text-xs rounded-full w-6 h-6 flex items-center justify-center hover:bg-black/80"
									title="Move"
								>
									↺
								</button>
								<button
									onClick={() => setSelfHidden(true)}
									className="bg-black/60 text-white text-xs rounded-full w-6 h-6 flex items-center justify-center hover:bg-black/80"
									title="Hide"
								>
									✕
								</button>
							</div>
						</div>
					</div>
				)}

				{/* Show self-video again button */}
				{selfHidden && (
					<button
						onClick={() => setSelfHidden(false)}
						className="absolute bottom-20 right-3 z-10 bg-black/50 backdrop-blur-sm text-white text-xs px-3 py-1.5 rounded-full hover:bg-black/70 transition"
					>
						Show self
					</button>
				)}

				{/* ── 3-dot settings button (desktop only) ───────────────── */}
				{!isMobile && (
					<button
						onClick={() => setShowSettings((v) => !v)}
						className="absolute top-4 right-4 z-20 bg-black/50 backdrop-blur-sm text-white p-2 rounded-full hover:bg-black/70 transition"
						title="Device Settings"
					>
						<SettingsSVG className="h-5 w-5" />
					</button>
				)}
			</div>

			{/* ── Bottom controls ────────────────────────────────────────── */}
			<div className="shrink-0 bg-gray-900/90 backdrop-blur-md border-t border-white/10 px-4 py-4">
				<div className="flex items-center justify-center gap-4">
					{/* Toggle Video */}
					<button
						onClick={onToggleVideo}
						className={`p-3.5 rounded-full transition ${
							isVideoEnabled
								? 'bg-gray-700 text-white hover:bg-gray-600'
								: 'bg-red-500/80 text-white hover:bg-red-500'
						}`}
						title={isVideoEnabled ? 'Turn off camera' : 'Turn on camera'}
					>
						{isVideoEnabled ? (
							<VideoCallSVG className="h-6 w-6" />
						) : (
							<VideoOffSVG className="h-6 w-6" />
						)}
					</button>

					{/* Toggle Audio */}
					<button
						onClick={onToggleAudio}
						className={`p-3.5 rounded-full transition ${
							isAudioEnabled
								? 'bg-gray-700 text-white hover:bg-gray-600'
								: 'bg-red-500/80 text-white hover:bg-red-500'
						}`}
						title={isAudioEnabled ? 'Mute' : 'Unmute'}
					>
						{isAudioEnabled ? (
							<MicrophoneSVG className="h-6 w-6" />
						) : (
							<MicrophoneOffSVG className="h-6 w-6" />
						)}
					</button>

					{/* End Call */}
					<button
						onClick={onHangUp}
						className="p-3.5 rounded-full bg-red-600 text-white hover:bg-red-500 transition"
						title="End call"
					>
						<EndCallSVG className="h-6 w-6" />
					</button>
				</div>
			</div>

			{/* ── Device Settings Panel ──────────────────────────────────── */}
			{showSettings && (
				<CallDeviceSettings
					onClose={() => setShowSettings(false)}
					onSwitchCamera={onSwitchCamera}
					onSwitchMicrophone={onSwitchMicrophone}
				/>
			)}
		</div>
	);
}
