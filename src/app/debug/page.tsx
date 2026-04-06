'use client';

import { Button } from '@/components/ui/atoms/Button';
import { toast } from '@/components/ui/display/Toast';
import { CallingNotification } from '@/components/ui/features/CallingComponents/CallingNotification';
import { StartCalling } from '@/components/ui/features/CallingComponents/StartCalling';
import { VideoCalling } from '@/components/ui/features/CallingComponents/VideoCalling';
import { useClerkUser } from '@/context/ClerkUserContext';
import { fullNameParser } from '@/lib/utilities';
import { useCallback, useRef, useState } from 'react';

export default function DebugPage() {
	const { user } = useClerkUser();
	const [count, setCount] = useState(0);
	const [handler, setHandler] = useState<string[]>([]);
	const [debugLocalStream, setDebugLocalStream] = useState<MediaStream | null>(
		null
	);
	const debugStreamRef = useRef<MediaStream | null>(null);

	const acquireLocalStream = useCallback(async () => {
		try {
			const stream = await navigator.mediaDevices.getUserMedia({
				audio: true,
				video: {
					width: { ideal: 1280 },
					height: { ideal: 720 },
					facingMode: 'user',
				},
			});
			debugStreamRef.current = stream;
			setDebugLocalStream(stream);
			return stream;
		} catch (err) {
			console.error('Failed to get media stream:', err);
			toast.error('Camera/mic permission denied');
			return null;
		}
	}, []);

	const releaseLocalStream = useCallback(() => {
		if (debugStreamRef.current) {
			debugStreamRef.current.getTracks().forEach((t) => t.stop());
			debugStreamRef.current = null;
		}
		setDebugLocalStream(null);
	}, []);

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
						<div className='<div className="flex flex-row gap-0.5 flex-wrap">'>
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
									const stream = await acquireLocalStream();
									if (stream) addHandler('videoCalling');
								}}
								size="sm"
							>
								Video Calling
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
			/>
		</>
	);
}
