'use client';

import { RejectCallSVG } from '@/components/svg/RejectCallSVG';
import { Modal } from '@/components/ui/atoms/Modal';
import { AvatarFrame } from '@/components/ui/display/AvatarFrame';
import { useCallSound } from '@/hooks/useCallSound';
import { MediaControls } from './MediaControls';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface StartCallingProps {
	isOpen: boolean;
	isLoading: boolean;
	onClose: () => void;
	calleeName: string;
	calleeAvatar?: string | null;
	/** Called when the user taps the End Call button */
	onEndCall: () => void;
	/** Forwarded to MediaControls — called when user switches mic device */
	onMicDeviceChange?: (deviceId: string) => void;
	/** Forwarded to MediaControls — called when user switches camera device */
	onCamDeviceChange?: (deviceId: string) => void;
}

// ─── Component ───────────────────────────────────────────────────────────────

export function StartCalling({
	isOpen,
	isLoading,
	onClose,
	calleeName,
	calleeAvatar,
	onEndCall,
	onMicDeviceChange,
	onCamDeviceChange,
}: StartCallingProps) {
	useCallSound(isOpen && !isLoading, 'outgoing', 0.05);

	const handleEndCall = () => {
		onEndCall();
		onClose();
	};

	return (
		<Modal
			isOpen={isOpen}
			onClose={onClose}
			closeOnOutsideClick={false}
			closeOnEsc={false}
			className="w-full max-w-xs sm:max-w-sm mx-4 overflow-hidden bg-linear-to-br from-slate-900 via-indigo-900 to-purple-900 text-white"
		>
			<div className="flex flex-col items-center gap-5 px-5 sm:px-7 pt-8 pb-10">
				{/* ── Avatar with pulse ring ── */}
				<div className="relative flex items-center justify-center">
					<span className="absolute inline-flex h-24 w-24 rounded-full bg-indigo-500 opacity-25 animate-ping" />
					<span className="absolute inline-flex h-20 w-20 rounded-full bg-indigo-400 opacity-20 animate-ping [animation-delay:0.3s]" />
					<AvatarFrame
						avatarUrl={calleeAvatar}
						frameWidth={20}
						username={calleeName}
						className="ring-2 ring-indigo-400 ring-offset-2 ring-offset-slate-900"
					/>
				</div>

				{/* ── Callee info ── */}
				<div className="text-center space-y-1">
					<p className="text-lg sm:text-xl font-semibold tracking-wide">
						{calleeName}
					</p>
					<p className="text-sm text-indigo-300">
						Calling
						<span className="animate-pulse">…</span>
					</p>
				</div>

				{/* ── Media controls ── */}
				<MediaControls
					isOpen={isOpen}
					onMicDeviceChange={onMicDeviceChange}
					onCamDeviceChange={onCamDeviceChange}
				/>

				{/* ── End call button ── */}
				<div className="flex flex-col items-center gap-2 mt-2">
					<button
						onClick={handleEndCall}
						aria-label="End call"
						className="w-14 h-14 sm:w-16 sm:h-16 rounded-full bg-red-500 hover:bg-red-400 active:scale-95 transition-all duration-150 flex items-center justify-center shadow-lg shadow-red-900/40 disabled:bg-red-700 disabled:hover:bg-red-700 disabled:cursor-not-allowed"
						disabled={isLoading}
					>
						<RejectCallSVG className="h-7 w-7 text-white" />
					</button>
					<span className="text-xs text-gray-300 font-medium">End call</span>
				</div>
			</div>
		</Modal>
	);
}
