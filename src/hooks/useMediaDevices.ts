'use client';

import { useCallback, useEffect, useRef, useState } from 'react';

// ─── Constants ────────────────────────────────────────────────────────────────

const LS_KEY_MIC = 'preferred_mic_device_id';
const LS_KEY_CAM = 'preferred_cam_device_id';
const LS_KEY_MIC_ENABLED = 'media-pref-mic';
const LS_KEY_CAM_ENABLED = 'media-pref-cam';

// ─── Types ────────────────────────────────────────────────────────────────────

export type PermissionState = 'idle' | 'pending' | 'granted' | 'denied';

export interface MediaDeviceEntry {
	deviceId: string;
	label: string;
}

export interface UseMediaDevicesReturn {
	/** All available audio-input (microphone) devices */
	microphones: MediaDeviceEntry[];
	/** All available video-input (camera) devices */
	cameras: MediaDeviceEntry[];

	/** Currently selected microphone deviceId */
	selectedMicId: string | null;
	/** Currently selected camera deviceId */
	selectedCamId: string | null;

	/** Persist a new microphone selection to state + localStorage */
	selectMic: (deviceId: string) => void;
	/** Persist a new camera selection to state + localStorage */
	selectCam: (deviceId: string) => void;

	/** User's last mic-enabled preference (null = never toggled, defaults ON) */
	micEnabledPref: boolean | null;
	/** User's last cam-enabled preference (null = never toggled, defaults ON) */
	camEnabledPref: boolean | null;
	/** Persist mic-enabled preference to state + localStorage */
	setMicEnabledPref: (enabled: boolean) => void;
	/** Persist cam-enabled preference to state + localStorage */
	setCamEnabledPref: (enabled: boolean) => void;

	/** Whether device enumeration is still in progress */
	isEnumerating: boolean;
	/**
	 * Permission status for media access.
	 * `idle`    — permission not yet requested (call `requestPermissions`)
	 * `pending` — waiting for the user's browser prompt
	 * `granted` — permission accepted, devices are labelled
	 * `denied`  — permission refused or an error occurred
	 */
	permissionState: PermissionState;

	/**
	 * Ask the browser for mic + camera permission, then enumerate devices.
	 * Returns `'granted'` or `'denied'` so callers can react immediately.
	 * No-ops (returns current result) when already pending or granted.
	 */
	requestPermissions: () => Promise<'granted' | 'denied'>;

	/**
	 * Re-enumerate devices without requesting new permissions.
	 * Useful when the user plugs in / removes a device.
	 */
	refresh: () => Promise<void>;
}

// ─── Helpers ──────────────────────────────────────────────────────────────────

function readLS(key: string): string | null {
	try {
		return localStorage.getItem(key);
	} catch {
		return null;
	}
}

function readBoolLS(key: string): boolean | null {
	const v = readLS(key);
	if (v === null || v === 'true') return true;
	if (v === 'false') return false;
	return null;
}

function writeLS(key: string, value: string): void {
	try {
		localStorage.setItem(key, value);
	} catch {
		// Silently ignore — storage quota exceeded or private-mode restrictions
	}
}

function toEntry(d: MediaDeviceInfo, idx: number): MediaDeviceEntry {
	return {
		deviceId: d.deviceId,
		// Browsers hide the label until permission is granted; fall back to a
		// human-readable placeholder so the list is still usable during the
		// permission prompt.
		label: d.label || `Device ${idx + 1}`,
	};
}

// ─── Hook ─────────────────────────────────────────────────────────────────────

/**
 * Enumerates available microphones and cameras, persists the user's selection
 * to `localStorage`, and provides a permission-request flow.
 *
 * Designed to be the single source of truth for device state in
 * `VideoCall.tsx` (and any other call-related component).
 *
 * @example
 * ```tsx
 * const { microphones, cameras, selectedMicId, selectMic, requestPermissions } =
 *   useMediaDevices();
 * ```
 */
export function useMediaDevices(): UseMediaDevicesReturn {
	const [microphones, setMicrophones] = useState<MediaDeviceEntry[]>([]);
	const [cameras, setCameras] = useState<MediaDeviceEntry[]>([]);

	const [selectedMicId, setSelectedMicId] = useState<string | null>(() =>
		readLS(LS_KEY_MIC)
	);
	const [selectedCamId, setSelectedCamId] = useState<string | null>(() =>
		readLS(LS_KEY_CAM)
	);

	const [micEnabledPref, setMicEnabledPrefState] = useState<boolean | null>(
		() => readBoolLS(LS_KEY_MIC_ENABLED)
	);
	const [camEnabledPref, setCamEnabledPrefState] = useState<boolean | null>(
		() => readBoolLS(LS_KEY_CAM_ENABLED)
	);

	const [isEnumerating, setIsEnumerating] = useState(false);
	const [permissionState, setPermissionState] =
		useState<PermissionState>('idle');

	// Keep a ref to any temp stream acquired for permissions so we can stop it
	// immediately — we only need it to unlock device labels.
	const permStreamRef = useRef<MediaStream | null>(null);

	// ── Enumerate ──────────────────────────────────────────────────────────────

	const enumerate = useCallback(async () => {
		if (!navigator?.mediaDevices?.enumerateDevices) return;

		setIsEnumerating(true);
		try {
			const all = await navigator.mediaDevices.enumerateDevices();

			const mics = all.filter((d) => d.kind === 'audioinput').map(toEntry);

			const cams = all.filter((d) => d.kind === 'videoinput').map(toEntry);

			setMicrophones(mics);
			setCameras(cams);

			// Auto-select the stored preference if it still exists in the list,
			// otherwise fall back to the first available device.
			setSelectedMicId((prev) => {
				if (prev && mics.some((d) => d.deviceId === prev)) return prev;
				const fallback = mics[0]?.deviceId ?? null;
				if (fallback) writeLS(LS_KEY_MIC, fallback);
				return fallback;
			});

			setSelectedCamId((prev) => {
				if (prev && cams.some((d) => d.deviceId === prev)) return prev;
				const fallback = cams[0]?.deviceId ?? null;
				if (fallback) writeLS(LS_KEY_CAM, fallback);
				return fallback;
			});
		} finally {
			setIsEnumerating(false);
		}
	}, []);

	// ── Permission request ─────────────────────────────────────────────────────

	const requestPermissions = useCallback(async (): Promise<
		'granted' | 'denied'
	> => {
		if (permissionState === 'granted') return 'granted';
		// While a prompt is already in-flight, bail conservatively.
		if (permissionState === 'pending') return 'denied';
		if (!navigator?.mediaDevices?.getUserMedia) {
			setPermissionState('denied');
			return 'denied';
		}

		setPermissionState('pending');
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: true,
				video: true,
			});
			// Stop all tracks immediately — we only needed the prompt to unlock labels
			stream.getTracks().forEach((t) => t.stop());
			permStreamRef.current = null;
			setPermissionState('granted');
			await enumerate();
			return 'granted';
		} catch {
			setPermissionState('denied');
			// Still try to list devices even without full permission
			// (some browsers expose deviceIds without labels in this case)
			await enumerate();
			return 'denied';
		}
	}, [permissionState, enumerate]);

	// ── Refresh ────────────────────────────────────────────────────────────────

	const refresh = useCallback(async () => {
		await enumerate();
	}, [enumerate]);

	// ── Device-change listener ──────────────────────────────────────────────────

	useEffect(() => {
		if (!navigator?.mediaDevices) return;

		// Eager enumeration on mount (labels may be unlocked from a previous session)
		enumerate();

		const handler = () => enumerate();
		navigator.mediaDevices.addEventListener('devicechange', handler);
		return () => {
			navigator.mediaDevices.removeEventListener('devicechange', handler);
			// Clean up any lingering permission stream
			permStreamRef.current?.getTracks().forEach((t) => t.stop());
		};
	}, [enumerate]);

	// ── Selectors ──────────────────────────────────────────────────────────────

	const selectMic = useCallback((deviceId: string) => {
		setSelectedMicId(deviceId);
		writeLS(LS_KEY_MIC, deviceId);
	}, []);

	const selectCam = useCallback((deviceId: string) => {
		setSelectedCamId(deviceId);
		writeLS(LS_KEY_CAM, deviceId);
	}, []);

	const setMicEnabledPref = useCallback((enabled: boolean) => {
		setMicEnabledPrefState(enabled);
		writeLS(LS_KEY_MIC_ENABLED, String(enabled));
	}, []);

	const setCamEnabledPref = useCallback((enabled: boolean) => {
		setCamEnabledPrefState(enabled);
		writeLS(LS_KEY_CAM_ENABLED, String(enabled));
	}, []);

	return {
		microphones,
		cameras,
		selectedMicId,
		selectedCamId,
		selectMic,
		selectCam,
		micEnabledPref,
		camEnabledPref,
		setMicEnabledPref,
		setCamEnabledPref,
		isEnumerating,
		permissionState,
		requestPermissions,
		refresh,
	};
}
