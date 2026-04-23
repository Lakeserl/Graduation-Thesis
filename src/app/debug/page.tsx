'use client';

import { useClerkUser } from '@/components/context/ClerkUserContext';
import { useMediaDevicesContext } from '@/components/context/MediaDevicesContext';
import { Button } from '@/components/ui/atoms/Button';
import { Modal } from '@/components/ui/atoms/Modal';
import { toast } from '@/components/ui/display/Toast';
import { CallingNotification } from '@/components/ui/features/CallingComponents/CallingNotification';
import { StartCalling } from '@/components/ui/features/CallingComponents/StartCalling';
import { VideoCalling } from '@/components/ui/features/CallingComponents/VideoCalling';
import { CalibrationStep } from '@/components/ui/informations/CalibrationStep';
import { FineTuningStep } from '@/components/ui/informations/FineTuningStep';
import {
	audioMediaConfig,
	fullNameParser,
	videoMediaConfig,
} from '@/lib/utilities';
import { useAuth } from '@clerk/nextjs';
import { useCallback, useRef, useState } from 'react';

export default function DebugPage() {
	const { getToken } = useAuth();
	const { user, setIsPreloadRecognitionDismissed } = useClerkUser();
	const {
		selectedMicId,
		selectedCamId,
		micEnabled,
		camEnabled,
		selectMic,
		selectCam,
	} = useMediaDevicesContext();
	const [count, setCount] = useState(0);
	const [handler, setHandler] = useState<string[]>([]);
	const [debugLocalStream, setDebugLocalStream] = useState<MediaStream | null>(
		null
	);
	const debugStreamRef = useRef<MediaStream | null>(null);

	const acquireLocalStream = useCallback(async () => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: audioMediaConfig(selectedMicId),
				video: videoMediaConfig(selectedCamId),
			});

			if (micEnabled === false)
				stream.getAudioTracks().forEach((t) => (t.enabled = false));
			if (camEnabled === false)
				stream.getVideoTracks().forEach((t) => (t.enabled = false));

			debugStreamRef.current = stream;
			setDebugLocalStream(stream);
			return stream;
		} catch (err) {
			console.error('Failed to get media stream:', err);
			toast.error(
				'Failed to access camera and microphone. Please check permissions and try again.'
			);
			return null;
		}
	}, [selectedMicId, selectedCamId, micEnabled, camEnabled]);

	const releaseLocalStream = useCallback(() => {
		if (debugStreamRef.current) {
			debugStreamRef.current.getTracks().forEach((t) => t.stop());
			debugStreamRef.current = null;
		}
		setDebugLocalStream(null);
	}, []);

	const handleMicDeviceChange = useCallback(
		async (deviceId: string) => {
			const stream = debugStreamRef.current;
			if (!stream) return;
			try {
				const tempStream = await navigator.mediaDevices.getUserMedia({
					audio: audioMediaConfig(deviceId),
				});
				const [newTrack] = tempStream.getAudioTracks();
				if (!newTrack) return;

				const [oldTrack] = stream.getAudioTracks();
				newTrack.enabled = oldTrack?.enabled ?? true;

				const newStream = new MediaStream();
				newStream.addTrack(newTrack);
				stream.getVideoTracks().forEach((t) => newStream.addTrack(t));

				if (oldTrack) oldTrack.stop();

				selectMic(deviceId);
				debugStreamRef.current = newStream;
				setDebugLocalStream(newStream);
			} catch (err) {
				console.error('[Debug] Failed to switch mic device:', err);
				toast.error('Failed to switch microphone device.');
			}
		},
		[selectMic]
	);

	const handleCamDeviceChange = useCallback(
		async (deviceId: string) => {
			const stream = debugStreamRef.current;
			if (!stream) return;
			try {
				const tempStream = await navigator.mediaDevices.getUserMedia({
					video: videoMediaConfig(deviceId),
				});
				const [newTrack] = tempStream.getVideoTracks();
				if (!newTrack) return;

				const [oldTrack] = stream.getVideoTracks();
				newTrack.enabled = oldTrack?.enabled ?? true;

				const newStream = new MediaStream();
				stream.getAudioTracks().forEach((t) => newStream.addTrack(t));
				newStream.addTrack(newTrack);

				if (oldTrack) oldTrack.stop();

				selectCam(deviceId);
				debugStreamRef.current = newStream;
				setDebugLocalStream(newStream);
			} catch (err) {
				console.error('[Debug] Failed to switch cam device:', err);
				toast.error('Failed to switch camera device.');
			}
		},
		[selectCam]
	);

	const addHandler = (key: string) => {
		setHandler((prev) => (prev.includes(key) ? prev : [...prev, key]));
		console.log(`Added handler: ${key}`);
	};
	const removeHandler = (key: string) => {
		setHandler((prev) => prev.filter((h) => h !== key));
		console.log(`Removed handler: ${key}`);
	};

	const fullName = fullNameParser(user?.firstName, user?.lastName);

	return (
		<>
			<div className="max-w-3xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
				<h1 className="text-3xl font-bold">Debug Page</h1>
				<p className="text-gray-700 mb-2">
					This page is for testing and debugging purposes.
				</p>
				<div className="flex flex-col gap-5">
					<div>
						<p>Alert and Toast (Current Count for test: {count})</p>
						<div className="flex flex-row gap-0.5 flex-wrap">
							<Button
								onClick={() => {
									setCount(count + 1);
									alert(`Button clicked! Count: ${count}`);
								}}
								size="sm"
							>
								Alert Button
							</Button>
							<Button
								onClick={() => {
									setCount(count + 1);
									toast.success(`Success toast! Count: ${count}`);
								}}
								size="sm"
							>
								Success Toast
							</Button>
							<Button
								onClick={() => {
									setCount(count + 1);
									toast.error(`Lorem ipsum dolor sit amet, consectetur adipiscing elit,
sed do eiusmod tempor incididunt ut labore et dolore magna
aliqua. Ut enim ad minim veniam, quis nostrud exercitation
ullamco laboris nisi ut aliquip ex ea commodo consequat.
Duis aute irure dolor in reprehenderit in voluptate velit
esse cillum dolore eu fugiat nulla pariatur. Excepteur sint
occaecat cupidatat non proident, sunt in culpa qui officia
deserunt mollit anim id est laborum. Count: ${count}`);
								}}
								size="sm"
							>
								Error Toast
							</Button>
							<Button
								onClick={() => {
									setCount(count + 1);
									toast.info(`Info toast! Count: ${count}`);
								}}
								size="sm"
							>
								Info Toast
							</Button>
							<Button
								onClick={() => {
									setCount(count + 1);
									toast.warning(`Warning toast! Count: ${count}`);
								}}
								size="sm"
							>
								Warning Toast
							</Button>
						</div>
					</div>
					<div>
						<p>Calling</p>
						<div className="flex flex-row gap-0.5 flex-wrap">
							<Button onClick={() => addHandler('startCalling')} size="sm">
								Start Calling
							</Button>
							<Button
								onClick={() => addHandler('callingNotification')}
								size="sm"
							>
								Calling Notification
							</Button>
							<Button
								onClick={async () => {
									addHandler('videoCalling:loading');
									const stream = await acquireLocalStream();
									if (stream) addHandler('videoCalling');
									removeHandler('videoCalling:loading');
								}}
								size="sm"
								isLoading={handler.includes('videoCalling:loading')}
							>
								Video Calling
							</Button>
						</div>
					</div>
					<div>
						<p>Utilize</p>
						<div className="flex flex-row gap-0.5 flex-wrap">
							<Button
								onClick={async () => {
									addHandler('getToken:loading');
									await new Promise((resolve) => setTimeout(resolve, 100)); // Simulate loading delay
									const token = await getToken();
									toast.info(`Current user token: ${token}`);
									console.info('Current user token:', token);
									removeHandler('getToken:loading');
								}}
								size="sm"
								isLoading={handler.includes('getToken:loading')}
							>
								Get current user token
							</Button>
							<Button
								onClick={async () => {
									addHandler('getUserId:loading');
									await new Promise((resolve) => setTimeout(resolve, 10)); // Simulate loading delay
									const userId = user?.id || 'No user';
									toast.info(`Current user ID: ${userId}`);
									console.info('Current user ID:', userId);
									removeHandler('getUserId:loading');
								}}
								size="sm"
								isLoading={handler.includes('getUserId:loading')}
							>
								Get current user ID
							</Button>
							<Button
								onClick={async () => {
									addHandler('resetIsPreloadRecognitionDismissed:loading');
									await setIsPreloadRecognitionDismissed(null, true);
									toast.success(
										'User isPreloadRecognitionDismissed reset to null'
									);
									removeHandler('resetIsPreloadRecognitionDismissed:loading');
								}}
								size="sm"
								isLoading={handler.includes(
									'resetIsPreloadRecognitionDismissed:loading'
								)}
							>
								Reset PreloadRecognitionDismissed to null (for testing
								PreloadRecognitionModal)
							</Button>
						</div>
					</div>
					<div>
						<p>Backend WS</p>
						<div className="flex flex-row gap-0.5 flex-wrap">
							<Button
								onClick={async () => {
									addHandler('calibrationStep');
								}}
								size="sm"
								isLoading={handler.includes('calibrationStep')}
							>
								Calibration
							</Button>
							<Button
								onClick={() => {
									addHandler('fineTuningStep');
								}}
								size="sm"
								isLoading={handler.includes('fineTuningStep')}
							>
								Fine Tuning
							</Button>
						</div>
					</div>
				</div>
			</div>
			<StartCalling
				key={'startCalling'}
				calleeName={fullName}
				calleeAvatar={user?.imageUrl}
				isOpen={handler.includes('startCalling')}
				isLoading={handler.includes('startCalling:loading')}
				onClose={() => toast.success('Call Ended')}
				onEndCall={() => removeHandler('startCalling')}
			/>
			<CallingNotification
				key={'callingNotification'}
				callerName={fullName}
				callerAvatar={user?.imageUrl}
				isOpen={handler.includes('callingNotification')}
				isLoading={handler.includes('callingNotification:loading')}
				onClose={() => {}}
				onAccept={() => {
					removeHandler('callingNotification');
					toast.success('Call Accepted');
				}}
				onReject={() => {
					removeHandler('callingNotification');
					toast.error('Call Rejected');
				}}
				onSnooze={(minutes) => {
					addHandler('callingNotification:loading');
					setTimeout(() => {
						removeHandler('callingNotification');
						removeHandler('callingNotification:loading');
						toast.warning(`Snooze ended after ${minutes} minutes`);
					}, 3 * 1000);
				}}
			/>
			<VideoCalling
				isOpen={handler.includes('videoCalling')}
				localStream={debugLocalStream}
				remoteStream={undefined}
				remoteName={fullName}
				remoteAvatar={user?.imageUrl || null}
				isConnecting={true}
				onEndCall={() => {
					removeHandler('videoCalling');
					releaseLocalStream();
				}}
				onMicDeviceChange={handleMicDeviceChange}
				onCamDeviceChange={handleCamDeviceChange}
				onSpeechTranscript={(transcript) => {
					console.log('Received speech transcript:', transcript);
				}}
				onSignLanguageTranscript={(word) => {
					console.log(`Received sign language word:`, word);
				}}
			/>
			<Modal
				isOpen={handler.includes('calibrationStep')}
				onClose={() => {
					removeHandler('calibrationStep');
					toast.error('Calibration Modal Closed');
				}}
				closeOnOutsideClick={false}
				closeOnEsc={false}
				showCloseButton={false}
				className={`p-6 w-full mx-4 max-w-4xl`}
				zIndex={60}
			>
				<CalibrationStep
					enabled={handler.includes('calibrationStep')}
					onDone={() => {
						toast.success('Calibration Done');
						removeHandler('calibrationStep');
					}}
					onCancel={() => {
						toast.error('Calibration Cancelled');
						removeHandler('calibrationStep');
					}}
				/>
			</Modal>
			<Modal
				isOpen={handler.includes('fineTuningStep')}
				onClose={() => {
					removeHandler('fineTuningStep');
					toast.error('Fine-tuning Modal Closed');
				}}
				closeOnOutsideClick={false}
				closeOnEsc={false}
				showCloseButton={false}
				className={`p-6 w-full mx-4 max-w-4xl`}
				zIndex={60}
			>
				<FineTuningStep
					enabled={handler.includes('fineTuningStep')}
					onDone={() => {
						toast.success('Fine-tuning Done');
						removeHandler('fineTuningStep');
					}}
					onCancel={() => {
						toast.error('Fine-tuning Cancelled');
						removeHandler('fineTuningStep');
					}}
				/>
			</Modal>
		</>
	);
}
