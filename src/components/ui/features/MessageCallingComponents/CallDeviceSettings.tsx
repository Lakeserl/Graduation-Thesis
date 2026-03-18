'use client';

import { useEffect, useRef, useState } from 'react';

interface MediaDeviceOption {
	deviceId: string;
	label: string;
}

interface CallDeviceSettingsProps {
	onClose: () => void;
	onSwitchCamera: (deviceId: string) => Promise<void>;
	onSwitchMicrophone: (deviceId: string) => Promise<void>;
}

export function CallDeviceSettings({
	onClose,
	onSwitchCamera,
	onSwitchMicrophone,
}: CallDeviceSettingsProps) {
	const [cameras, setCameras] = useState<MediaDeviceOption[]>([]);
	const [microphones, setMicrophones] = useState<MediaDeviceOption[]>([]);
	const [speakers, setSpeakers] = useState<MediaDeviceOption[]>([]);
	const panelRef = useRef<HTMLDivElement>(null);

	useEffect(() => {
		async function loadDevices() {
			try {
				const devices = await navigator.mediaDevices.enumerateDevices();
				setCameras(
					devices
						.filter((d) => d.kind === 'videoinput')
						.map((d) => ({
							deviceId: d.deviceId,
							label: d.label || `Camera ${d.deviceId.slice(0, 5)}`,
						}))
				);
				setMicrophones(
					devices
						.filter((d) => d.kind === 'audioinput')
						.map((d) => ({
							deviceId: d.deviceId,
							label: d.label || `Microphone ${d.deviceId.slice(0, 5)}`,
						}))
				);
				setSpeakers(
					devices
						.filter((d) => d.kind === 'audiooutput')
						.map((d) => ({
							deviceId: d.deviceId,
							label: d.label || `Speaker ${d.deviceId.slice(0, 5)}`,
						}))
				);
			} catch {
				console.error('[CallDeviceSettings] Failed to enumerate devices');
			}
		}
		loadDevices();
	}, []);

	// Close on click outside
	useEffect(() => {
		const handleClick = (e: MouseEvent) => {
			if (panelRef.current && !panelRef.current.contains(e.target as Node)) {
				onClose();
			}
		};
		document.addEventListener('mousedown', handleClick);
		return () => document.removeEventListener('mousedown', handleClick);
	}, [onClose]);

	const handleSpeakerChange = (deviceId: string) => {
		// setSinkId is available on HTMLMediaElement in supporting browsers
		const remoteVideo =
			document.querySelector<HTMLVideoElement>('video:not([muted])');
		if (remoteVideo && 'setSinkId' in remoteVideo) {
			(
				remoteVideo as HTMLVideoElement & {
					setSinkId: (id: string) => Promise<void>;
				}
			)
				.setSinkId(deviceId)
				.catch(console.error);
		}
	};

	return (
		<div
			ref={panelRef}
			className="absolute top-14 right-4 z-30 bg-gray-800 border border-gray-700 rounded-xl shadow-2xl p-4 w-72 text-white"
		>
			<h3 className="font-semibold text-sm mb-3">Device Settings</h3>

			{/* Camera */}
			{cameras.length > 0 && (
				<div className="mb-3">
					<label className="text-xs text-gray-400 block mb-1">Camera</label>
					<select
						onChange={(e) => onSwitchCamera(e.target.value)}
						className="w-full bg-gray-700 border border-gray-600 rounded-lg px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
					>
						{cameras.map((cam) => (
							<option key={cam.deviceId} value={cam.deviceId}>
								{cam.label}
							</option>
						))}
					</select>
				</div>
			)}

			{/* Microphone */}
			{microphones.length > 0 && (
				<div className="mb-3">
					<label className="text-xs text-gray-400 block mb-1">Microphone</label>
					<select
						onChange={(e) => onSwitchMicrophone(e.target.value)}
						className="w-full bg-gray-700 border border-gray-600 rounded-lg px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
					>
						{microphones.map((mic) => (
							<option key={mic.deviceId} value={mic.deviceId}>
								{mic.label}
							</option>
						))}
					</select>
				</div>
			)}

			{/* Speaker (output) */}
			{speakers.length > 0 && (
				<div className="mb-1">
					<label className="text-xs text-gray-400 block mb-1">Speaker</label>
					<select
						onChange={(e) => handleSpeakerChange(e.target.value)}
						className="w-full bg-gray-700 border border-gray-600 rounded-lg px-2.5 py-1.5 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
					>
						{speakers.map((spk) => (
							<option key={spk.deviceId} value={spk.deviceId}>
								{spk.label}
							</option>
						))}
					</select>
				</div>
			)}
		</div>
	);
}
