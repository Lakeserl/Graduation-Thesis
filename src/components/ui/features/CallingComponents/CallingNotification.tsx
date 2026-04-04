'use client';

import { AcceptCallSVG } from '@/components/svg/AcceptCallSVG';
import { RejectCallSVG } from '@/components/svg/RejectCallSVG';
import { Modal } from '@/components/ui/atoms/Modal';
import { AvatarFrame } from '@/components/ui/display/AvatarFrame';
import { useCallSound } from '@/hooks/useCallSound';
import { useState } from 'react';
import { MediaControls } from './MediaControls';

// ─── Constants ────────────────────────────────────────────────────────────────

const SNOOZE_OPTIONS = [
	{ value: 1, label: '1 minute' },
	{ value: 5, label: '5 minutes' },
	{ value: 10, label: '10 minutes' },
	{ value: 30, label: '30 minutes' },
	{ value: 60, label: '60 minutes' },
] as const;

// ─── Types ────────────────────────────────────────────────────────────────────

export interface CallingNotificationProps {
	isOpen: boolean;
	isLoading: boolean;
	onClose: () => void;
	callerName: string;
	callerAvatar?: string | null;
	/** Called when the user taps the green Accept button */
	onAccept: () => void;
	/** Called when the user taps the red Reject button */
	onReject: () => void;
	/** Called when the user selects a snooze duration from the dropdown */
	onSnooze?: (minutes: (typeof SNOOZE_OPTIONS)[number]['value']) => void;
	/** Forwarded to MediaControls — called when user switches mic device */
	onMicDeviceChange?: (deviceId: string) => void;
	/** Forwarded to MediaControls — called when user switches camera device */
	onCamDeviceChange?: (deviceId: string) => void;
}

// ─── Component ───────────────────────────────────────────────────────────────

export function CallingNotification({
	isOpen,
	isLoading,
	onClose,
	callerName,
	callerAvatar,
	onAccept,
	onReject,
	onSnooze,
	onMicDeviceChange,
	onCamDeviceChange,
}: CallingNotificationProps) {
	useCallSound(isOpen !== isLoading, 'incoming', 0.05);

	const [snoozedMinutes, setSnoozedMinutes] = useState<number | ''>('');

	// Reset snooze selection every time the notification opens.
	// Updating state during render (not in an effect) is the React-recommended
	// pattern for deriving state from prop changes — it avoids cascading renders.
	const [prevIsOpen, setPrevIsOpen] = useState(isOpen);
	if (prevIsOpen !== isOpen) {
		setPrevIsOpen(isOpen);
		if (isOpen) setSnoozedMinutes('');
	}

	const handleAccept = () => {
		onAccept();
		onClose();
	};

	const handleReject = () => {
		onReject();
		onClose();
	};

	const handleSnoozeChange = (e: React.ChangeEvent<HTMLSelectElement>) => {
		const raw = e.target.value;
		if (raw === '') {
			setSnoozedMinutes('');
			return;
		}
		const minutes = Number(raw) as (typeof SNOOZE_OPTIONS)[number]['value'];
		setSnoozedMinutes(minutes);

		if (onSnooze) onSnooze(minutes);
	};

	return (
		<Modal
			isOpen={isOpen}
			onClose={onClose}
			closeOnOutsideClick={false}
			closeOnEsc={false}
			className="w-full max-w-xs sm:max-w-sm mx-4 overflow-hidden bg-linear-to-br from-slate-900 via-indigo-900 to-purple-900 text-white"
		>
			<div className="flex flex-col items-center gap-5 px-5 sm:px-7 pt-8 pb-7">
				{/* ── Avatar with pulse ring ── */}
				<div className="relative flex items-center justify-center">
					<span className="absolute inline-flex h-24 w-24 rounded-full bg-indigo-500 opacity-25 animate-ping" />
					<span className="absolute inline-flex h-20 w-20 rounded-full bg-indigo-400 opacity-20 animate-ping [animation-delay:0.3s]" />
					<AvatarFrame
						avatarUrl={callerAvatar}
						frameWidth={20}
						username={callerName}
						className="ring-2 ring-indigo-400 ring-offset-2 ring-offset-slate-900"
					/>
				</div>

				{/* ── Caller info ── */}
				<div className="text-center space-y-1">
					<p className="text-lg sm:text-xl font-semibold tracking-wide">
						{callerName}
					</p>
					<p className="text-sm text-indigo-300 animate-pulse">
						Incoming call…
					</p>
				</div>

				{/* ── Accept / Reject buttons (same row) ── */}
				<div className="flex items-center justify-center gap-12 sm:gap-16">
					{/* Accept */}
					<div className="flex flex-col items-center gap-2">
						<button
							onClick={handleAccept}
							aria-label="Accept call"
							className="w-14 h-14 sm:w-16 sm:h-16 rounded-full bg-green-500 hover:bg-green-400 active:scale-95 transition-all duration-150 flex items-center justify-center shadow-lg shadow-green-900/40 disabled:bg-green-700 disabled:hover:bg-green-700 disabled:cursor-not-allowed"
							disabled={isLoading}
						>
							<AcceptCallSVG className="h-7 w-7 text-white" />
						</button>
						<span className="text-xs text-gray-300 font-medium">Accept</span>
					</div>

					{/* Reject */}
					<div className="flex flex-col items-center gap-2">
						<button
							onClick={handleReject}
							aria-label="Reject call"
							className="w-14 h-14 sm:w-16 sm:h-16 rounded-full bg-red-500 hover:bg-red-400 active:scale-95 transition-all duration-150 flex items-center justify-center shadow-lg shadow-red-900/40 disabled:bg-red-700 disabled:hover:bg-red-700 disabled:cursor-not-allowed"
							disabled={isLoading}
						>
							<RejectCallSVG className="h-7 w-7 text-white" />
						</button>
						<span className="text-xs text-gray-300 font-medium">Reject</span>
					</div>
				</div>

				{/* ── Media controls ── */}
				<MediaControls
					isOpen={isOpen}
					onMicDeviceChange={onMicDeviceChange}
					onCamDeviceChange={onCamDeviceChange}
				/>

				{/* ── Snooze select ── */}
				<div className="w-full mt-1 space-y-2">
					<p className="text-xs text-gray-400 text-center leading-relaxed">
						Select a duration to stop getting calls from this person and reject
						them
					</p>
					<select
						value={snoozedMinutes}
						onChange={handleSnoozeChange}
						aria-label="Snooze calls duration"
						className="w-full bg-white/10 border border-white/20 hover:border-white/40 text-sm text-white rounded-xl px-3 py-2.5 focus:outline-none focus:ring-2 focus:ring-indigo-400 transition cursor-pointer appearance-none disabled:cursor-not-allowed disabled:opacity-50"
						disabled={isLoading}
					>
						<option value="" className="bg-slate-900 text-gray-200">
							-- Select duration --
						</option>
						{SNOOZE_OPTIONS.map(({ value, label }) => (
							<option
								key={value}
								value={value}
								className="bg-slate-900 text-gray-200"
							>
								{label}
							</option>
						))}
					</select>
				</div>
			</div>
		</Modal>
	);
}
