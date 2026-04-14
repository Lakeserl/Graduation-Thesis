'use client';

import {
	useMediaDevicesContext,
	type MediaDeviceEntry,
	type PermissionState,
} from '@/components/context/MediaDevicesContext';
import { ChevronDownSVG } from '@/components/svg/ChevronDownSVG';
import { MicrophoneOffSVG } from '@/components/svg/MicrophoneOffSVG';
import { MicrophoneSVG } from '@/components/svg/MicrophoneSVG';
import { SpinnerSVG } from '@/components/svg/SpinnerSVG';
import { VideoCallSVG } from '@/components/svg/VideoCallSVG';
import { VideoOffSVG } from '@/components/svg/VideoOffSVG';
import { toast } from '@/components/ui/display/Toast';
import { useEffect, useRef, useState } from 'react';

// ─── Types ────────────────────────────────────────────────────────────────────

export interface MediaControlsProps {
	/**
	 * Mirrors the parent modal's `isOpen`.
	 * When it flips `false → true`, permissions are requested automatically and
	 * both devices are enabled only if permission is granted.
	 * When it flips `true → false`, both devices reset to off.
	 */
	isOpen: boolean;
	/** Forwarded from useMediaDevices so the parent can open a stream */
	onMicDeviceChange?: (deviceId: string) => void;
	onCamDeviceChange?: (deviceId: string) => void;
	/** Notified whenever the mic enabled state changes */
	onMicEnabledChange?: (enabled: boolean) => void;
	/** Notified whenever the cam enabled state changes */
	onCamEnabledChange?: (enabled: boolean) => void;
}

// ─── Device dropdown ──────────────────────────────────────────────────────────

interface DeviceDropdownProps {
	devices: MediaDeviceEntry[];
	selectedId: string | null;
	permissionState: PermissionState;
	isEnumerating: boolean;
	onSelect: (deviceId: string) => void;
	onRequestPermissions: () => Promise<'granted' | 'denied'>;
}

function DeviceDropdown({
	devices,
	selectedId,
	permissionState,
	isEnumerating,
	onSelect,
	onRequestPermissions,
}: DeviceDropdownProps) {
	const isDenied = permissionState === 'denied';
	const isPending = permissionState === 'pending';

	if (isDenied) {
		return (
			<div className="flex flex-col items-start gap-2 p-3">
				<p className="text-xs text-red-400 leading-relaxed">
					Permission denied. Allow microphone &amp; camera access to select
					devices.
				</p>
				<button
					onClick={onRequestPermissions}
					className="text-xs text-indigo-300 hover:text-indigo-200 underline underline-offset-2 transition"
				>
					Ask again
				</button>
			</div>
		);
	}

	if (isPending || isEnumerating) {
		return (
			<p className="px-3 py-2 text-xs text-gray-400 animate-pulse">
				Loading devices…
			</p>
		);
	}

	if (devices.length === 0) {
		return <p className="px-3 py-2 text-xs text-gray-400">No devices found.</p>;
	}

	return (
		<ul role="listbox" className="py-1">
			{devices.map((d) => (
				<li
					key={d.deviceId}
					role="option"
					aria-selected={d.deviceId === selectedId}
					onClick={() => onSelect(d.deviceId)}
					className={`flex items-center gap-2 px-3 py-2 text-xs cursor-pointer transition rounded-lg mx-1 ${
						d.deviceId === selectedId
							? 'bg-indigo-600/60 text-white'
							: 'text-gray-200 hover:bg-white/10'
					}`}
				>
					{/* Active dot */}
					<span
						className={`w-1.5 h-1.5 rounded-full shrink-0 ${
							d.deviceId === selectedId ? 'bg-indigo-300' : 'bg-transparent'
						}`}
					/>
					<span className="truncate">{d.label}</span>
				</li>
			))}
		</ul>
	);
}

// ─── Control pill (icon + toggle + chevron) ───────────────────────────────────

type DeviceKind = 'mic' | 'cam';

interface ControlPillProps {
	kind: DeviceKind;
	enabled: boolean;
	isPending: boolean;
	onToggle: () => Promise<void>;
	devices: MediaDeviceEntry[];
	selectedId: string | null;
	permissionState: PermissionState;
	isEnumerating: boolean;
	onSelect: (deviceId: string) => void;
	onRequestPermissions: () => Promise<'granted' | 'denied'>;
}

function ControlPill({
	kind,
	enabled,
	isPending,
	onToggle,
	devices,
	selectedId,
	permissionState,
	isEnumerating,
	onSelect,
	onRequestPermissions,
}: ControlPillProps) {
	const [dropdownOpen, setDropdownOpen] = useState(false);
	const containerRef = useRef<HTMLDivElement>(null);

	// Close dropdown on outside click
	useEffect(() => {
		if (!dropdownOpen) return;
		const handler = (e: MouseEvent) => {
			if (
				containerRef.current &&
				!containerRef.current.contains(e.target as Node)
			) {
				setDropdownOpen(false);
			}
		};
		document.addEventListener('mousedown', handler);
		return () => document.removeEventListener('mousedown', handler);
	}, [dropdownOpen]);

	const handleSelect = (deviceId: string) => {
		onSelect(deviceId);
		setDropdownOpen(false);
	};

	const handleChevronClick = async () => {
		// If permission is denied, re-request before opening
		if (permissionState === 'denied' || permissionState === 'idle') {
			await onRequestPermissions();
		}
		setDropdownOpen((prev) => !prev);
	};

	const Icon =
		kind === 'mic'
			? enabled
				? MicrophoneSVG
				: MicrophoneOffSVG
			: enabled
				? VideoCallSVG
				: VideoOffSVG;

	const label = kind === 'mic' ? 'microphone' : 'camera';

	return (
		<div ref={containerRef} className="relative flex items-center">
			{/* ── Toggle button ── */}
			<button
				onClick={onToggle}
				disabled={isPending}
				aria-label={`${enabled ? 'Mute' : 'Unmute'} ${label}`}
				aria-pressed={enabled}
				className={`flex items-center justify-center w-9 h-9 rounded-l-xl transition-all duration-150 active:scale-95 disabled:cursor-not-allowed disabled:opacity-60 ${
					isPending
						? 'bg-white/10 text-white/50'
						: enabled
							? 'bg-white/15 hover:bg-white/25 text-white'
							: 'bg-red-500/80 hover:bg-red-500 text-white'
				}`}
			>
				{isPending ? (
					<SpinnerSVG className="h-4 w-4 animate-spin" />
				) : (
					<Icon className="h-4 w-4" />
				)}
			</button>

			{/* ── Chevron / expand button ── */}
			<button
				onClick={handleChevronClick}
				aria-label={`Select ${label} device`}
				aria-expanded={dropdownOpen}
				className={`flex items-center justify-center w-5 h-9 rounded-r-xl border-l border-white/10 transition-all duration-150 active:scale-95 ${
					enabled
						? 'bg-white/15 hover:bg-white/25 text-gray-300 hover:text-white'
						: 'bg-red-500/80 hover:bg-red-500 text-white/70 hover:text-white'
				}`}
			>
				<ChevronDownSVG
					className={`h-3 w-3 transition-transform duration-200 ${dropdownOpen ? 'rotate-180' : ''}`}
				/>
			</button>

			{/* ── Dropdown panel ── */}
			{dropdownOpen && (
				<div
					className="absolute bottom-full mb-2 left-1/2 -translate-x-1/2 z-50 min-w-50 max-w-65 w-max bg-slate-800 border border-white/10 rounded-xl shadow-xl shadow-black/40 overflow-hidden"
					role="dialog"
					aria-label={`${label} device selector`}
				>
					<p className="px-3 pt-2.5 pb-1 text-[11px] font-semibold uppercase tracking-wider text-gray-400">
						{kind === 'mic' ? 'Microphone' : 'Camera'}
					</p>
					<DeviceDropdown
						devices={devices}
						selectedId={selectedId}
						permissionState={permissionState}
						isEnumerating={isEnumerating}
						onSelect={handleSelect}
						onRequestPermissions={onRequestPermissions}
					/>
				</div>
			)}
		</div>
	);
}

// ─── MediaControls ────────────────────────────────────────────────────────────

/**
 * Shared mic + camera control strip used by both `CallingNotification` and
 * `StartCalling` (and the future `VideoCall` component).
 *
 * Owns enabled state internally — defaults to off, requests permissions when
 * the parent modal opens, and enables devices only when permission is granted.
 * Re-requests permission when the user tries to toggle on after a denial.
 */
export function MediaControls({
	isOpen,
	onMicDeviceChange,
	onCamDeviceChange,
	onMicEnabledChange,
	onCamEnabledChange,
}: MediaControlsProps) {
	const {
		microphones,
		cameras,
		selectedMicId,
		selectedCamId,
		selectMic,
		selectCam,
		micEnabled: micEnabledPersisted,
		camEnabled: camEnabledPersisted,
		setMicEnabled,
		setCamEnabled,
		isEnumerating,
		permissionState,
		requestPermissions,
	} = useMediaDevicesContext();

	// Both devices default to OFF — only enabled after permission is granted.
	const [micActive, setMicActive] = useState(false);
	const [camActive, setCamActive] = useState(false);

	// Track whether we've already fired the permission request for this open session
	// to avoid double-firing in React StrictMode or on fast re-renders.
	const hasRequestedRef = useRef(false);

	useEffect(() => {
		if (!isOpen) {
			// Modal closed — disable tracks but keep preference refs
			hasRequestedRef.current = false;
			setMicActive(false);
			setCamActive(false);
			onMicEnabledChange?.(false);
			onCamEnabledChange?.(false);
			return;
		}

		if (hasRequestedRef.current) return;
		hasRequestedRef.current = true;

		// Immediately disable while awaiting the prompt
		setMicActive(false);
		setCamActive(false);

		requestPermissions().then((result) => {
			if (result !== 'granted') return;

			// Restore from localStorage (first-ever open defaults to ON).
			const mic = micEnabledPersisted ?? true;
			const cam = camEnabledPersisted ?? true;
			setMicActive(mic);
			setCamActive(cam);
			onMicEnabledChange?.(mic);
			onCamEnabledChange?.(cam);
		});
		// requestPermissions is stable (useCallback), isOpen drives the trigger
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [isOpen]);

	// ── Permission-aware toggle handlers ───────────────────────────────────────

	const handleToggleMic = async () => {
		if (micActive) {
			setMicActive(false);
			setMicEnabled(false);
			onMicEnabledChange?.(false);
			return;
		}
		// Turning ON — re-request if not yet granted
		const result =
			permissionState === 'granted' ? 'granted' : await requestPermissions();
		if (result === 'granted') {
			setMicActive(true);
			setMicEnabled(true);
			onMicEnabledChange?.(true);
		}
	};

	const handleToggleCam = async () => {
		if (camActive) {
			setCamActive(false);
			setCamEnabled(false);
			onCamEnabledChange?.(false);
			return;
		}
		const result =
			permissionState === 'granted' ? 'granted' : await requestPermissions();
		if (result === 'granted') {
			setCamActive(true);
			setCamEnabled(true);
			onCamEnabledChange?.(true);
		}
	};

	// ── Device selection ───────────────────────────────────────────────────────

	const handleMicSelect = async (deviceId: string) => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: { deviceId: { exact: deviceId } },
			});
			stream.getTracks().forEach((t) => t.stop());
			selectMic(deviceId);
			onMicDeviceChange?.(deviceId);
		} catch {
			toast.error(
				'Microphone unavailable. Please check the device and try again.'
			);
		}
	};

	const handleCamSelect = async (deviceId: string) => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				video: { deviceId: { exact: deviceId } },
			});
			stream.getTracks().forEach((t) => t.stop());
			selectCam(deviceId);
			onCamDeviceChange?.(deviceId);
		} catch {
			toast.error('Camera unavailable. Please check the device and try again.');
		}
	};

	return (
		<div className="flex items-center justify-center gap-3">
			<ControlPill
				kind="mic"
				enabled={micActive}
				isPending={permissionState === 'pending'}
				onToggle={handleToggleMic}
				devices={microphones}
				selectedId={selectedMicId}
				permissionState={permissionState}
				isEnumerating={isEnumerating}
				onSelect={handleMicSelect}
				onRequestPermissions={requestPermissions}
			/>
			<ControlPill
				kind="cam"
				enabled={camActive}
				isPending={permissionState === 'pending'}
				onToggle={handleToggleCam}
				devices={cameras}
				selectedId={selectedCamId}
				permissionState={permissionState}
				isEnumerating={isEnumerating}
				onSelect={handleCamSelect}
				onRequestPermissions={requestPermissions}
			/>
		</div>
	);
}
