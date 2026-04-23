'use client';

import {
	createContext,
	useCallback,
	useContext,
	useEffect,
	useRef,
	useState,
} from 'react';
import { toast } from '../ui/display/Toast';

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

	/** Whether the microphone is enabled (null = never toggled, defaults ON) */
	micEnabled: boolean | null;
	/** Whether the camera is enabled (null = never toggled, defaults ON) */
	camEnabled: boolean | null;
	/** Persist mic-enabled state to state + localStorage */
	setMicEnabled: (enabled: boolean) => void;
	/** Persist cam-enabled state to state + localStorage */
	setCamEnabled: (enabled: boolean) => void;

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
		label: d.label || `Device ${idx + 1}`,
	};
}

// ─── Context ──────────────────────────────────────────────────────────────────

const MediaDevicesContext = createContext<UseMediaDevicesReturn | null>(null);

// ─── Provider ─────────────────────────────────────────────────────────────────

/**
 * Instantiates media-device state at the top of the tree so that every
 * descendant shares the same device list, selected IDs, permission state,
 * and enabled values.
 *
 * Mount this **above** any component that needs media-device information
 * (e.g. `SocketProvider`, `MediaControls`, debug page).
 */
export function MediaDevicesProvider({
	children,
}: {
	children: React.ReactNode;
}) {
	const [microphones, setMicrophones] = useState<MediaDeviceEntry[]>([]);
	const [cameras, setCameras] = useState<MediaDeviceEntry[]>([]);

	const [selectedMicId, setSelectedMicId] = useState<string | null>(() =>
		readLS(LS_KEY_MIC)
	);
	const [selectedCamId, setSelectedCamId] = useState<string | null>(() =>
		readLS(LS_KEY_CAM)
	);

	const [micEnabled, setMicEnabledState] = useState<boolean | null>(() =>
		readBoolLS(LS_KEY_MIC_ENABLED)
	);
	const [camEnabled, setCamEnabledState] = useState<boolean | null>(() =>
		readBoolLS(LS_KEY_CAM_ENABLED)
	);

	const [isEnumerating, setIsEnumerating] = useState(false);
	const [permissionState, setPermissionState] =
		useState<PermissionState>('idle');

	const permStreamRef = useRef<MediaStream | null>(null);

	// ── Enumerate ────────────────────────────────────────────────────────────

	const enumerate = useCallback(async () => {
		if (!navigator?.mediaDevices?.enumerateDevices) {
			const errText = 'Media Devices API not supported in this browser.';
			console.error(errText);
			toast.error(errText);
			return;
		}

		setIsEnumerating(true);
		try {
			const all = await navigator.mediaDevices.enumerateDevices();

			const mics = all.filter((d) => d.kind === 'audioinput').map(toEntry);
			const cams = all.filter((d) => d.kind === 'videoinput').map(toEntry);

			setMicrophones(mics);
			setCameras(cams);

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

	// ── Permission request ────────────────────────────────────────────────────

	const requestPermissions = useCallback(async (): Promise<
		'granted' | 'denied'
	> => {
		if (permissionState === 'granted') return 'granted';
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
			stream.getTracks().forEach((t) => t.stop());
			permStreamRef.current = null;
			setPermissionState('granted');
			await enumerate();
			return 'granted';
		} catch (err: unknown) {
			// NotAllowedError / SecurityError = user explicitly denied the browser prompt.
			// Any other error (e.g. NotReadableError — "Could not start video source")
			// means the browser prompt was accepted but the device itself failed.
			// In that case permission IS granted, so we must NOT lock out device selection.
			const isTrueDenial =
				err instanceof DOMException &&
				(err.name === 'NotAllowedError' || err.name === 'SecurityError');

			if (isTrueDenial) {
				setPermissionState('denied');
				await enumerate();
				return 'denied';
			}

			// Device error — permission was granted. Try audio-only so that
			// enumerateDevices can return fully-labelled device entries.
			try {
				const audioOnly = await navigator.mediaDevices.getUserMedia({
					audio: true,
				});
				audioOnly.getTracks().forEach((t) => t.stop());
			} catch {
				// Ignore — audio may also be unavailable, but permission is still granted.
			}

			setPermissionState('granted');
			await enumerate();
			return 'granted';
		}
	}, [permissionState, enumerate]);

	// ── Refresh ───────────────────────────────────────────────────────────────

	const refresh = useCallback(async () => {
		await enumerate();
	}, [enumerate]);

	// ── Device-change listener ────────────────────────────────────────────────

	useEffect(() => {
		if (!navigator?.mediaDevices) return;

		enumerate();

		const handler = () => enumerate();
		navigator.mediaDevices.addEventListener('devicechange', handler);
		return () => {
			navigator.mediaDevices.removeEventListener('devicechange', handler);
			permStreamRef.current?.getTracks().forEach((t) => t.stop());
		};
	}, [enumerate]);

	// ── Selectors ─────────────────────────────────────────────────────────────

	const selectMic = useCallback((deviceId: string) => {
		setSelectedMicId(deviceId);
		writeLS(LS_KEY_MIC, deviceId);
	}, []);

	const selectCam = useCallback((deviceId: string) => {
		setSelectedCamId(deviceId);
		writeLS(LS_KEY_CAM, deviceId);
	}, []);

	const setMicEnabled = useCallback((enabled: boolean) => {
		setMicEnabledState(enabled);
		writeLS(LS_KEY_MIC_ENABLED, String(enabled));
	}, []);

	const setCamEnabled = useCallback((enabled: boolean) => {
		setCamEnabledState(enabled);
		writeLS(LS_KEY_CAM_ENABLED, String(enabled));
	}, []);

	return (
		<MediaDevicesContext.Provider
			value={{
				microphones,
				cameras,
				selectedMicId,
				selectedCamId,
				selectMic,
				selectCam,
				micEnabled,
				camEnabled,
				setMicEnabled,
				setCamEnabled,
				isEnumerating,
				permissionState,
				requestPermissions,
				refresh,
			}}
		>
			{children}
		</MediaDevicesContext.Provider>
	);
}

// ─── Consumer hook ────────────────────────────────────────────────────────────

/**
 * Returns the shared media-device state from `MediaDevicesProvider`.
 * Must be used inside `MediaDevicesProvider`.
 */
export function useMediaDevicesContext(): UseMediaDevicesReturn {
	const ctx = useContext(MediaDevicesContext);
	if (!ctx) {
		throw new Error(
			'useMediaDevicesContext must be used inside MediaDevicesProvider'
		);
	}
	return ctx;
}
