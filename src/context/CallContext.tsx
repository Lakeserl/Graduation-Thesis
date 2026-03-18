'use client';

import { useCall, UseCallReturn } from '@/hooks/useCall';
import { useAuth } from '@clerk/nextjs';
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import {
	CallingScreen,
	IncomingCallModal,
	OutgoingCallModal,
} from '@/components/ui/features/MessageCallingComponents';
import { toast } from '@/components/ui/display/Toast';

const CallContext = createContext<UseCallReturn | null>(null);

export function useCallContext() {
	const ctx = useContext(CallContext);
	if (!ctx)
		throw new Error('useCallContext must be used within <CallProvider>');
	return ctx;
}

export function CallProvider({ children }: { children: React.ReactNode }) {
	const { userId } = useAuth();
	const call = useCall(userId ?? null);
	const [callDuration, setCallDuration] = useState(0);
	const durationTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);

	// Track call duration when connected
	useEffect(() => {
		if (call.callStatus === 'connected') {
			setCallDuration(0);
			durationTimerRef.current = setInterval(() => {
				setCallDuration((d) => d + 1);
			}, 1000);
		} else {
			if (durationTimerRef.current) {
				clearInterval(durationTimerRef.current);
				durationTimerRef.current = null;
			}
			if (call.callStatus === 'idle') setCallDuration(0);
		}

		return () => {
			if (durationTimerRef.current) clearInterval(durationTimerRef.current);
		};
	}, [call.callStatus]);

	// Show toast on call rejection
	const prevStatus = useRef(call.callStatus);
	useEffect(() => {
		if (prevStatus.current !== 'idle' && call.callStatus === 'idle') {
			if (
				prevStatus.current === 'calling' ||
				prevStatus.current === 'ringing'
			) {
				toast.info('Call ended');
			}
		}
		prevStatus.current = call.callStatus;
	}, [call.callStatus]);

	const handleCancel = () => {
		// Caller cancels — send CALL_REJECT via WebSocket (handled in useCall)
		call.rejectIncoming();
	};

	return (
		<CallContext.Provider value={call}>
			{children}

			{/* ── Outgoing call modal (caller waiting) ──────────────────── */}
			{call.callStatus === 'calling' && call.remotePeer && (
				<OutgoingCallModal
					receiver={call.remotePeer}
					onCancel={handleCancel}
				/>
			)}

			{/* ── Incoming call modal (receiver ringing) ────────────────── */}
			{call.callStatus === 'ringing' && call.remotePeer && (
				<IncomingCallModal
					caller={call.remotePeer}
					onAccept={call.acceptIncoming}
					onDecline={call.rejectIncoming}
					onStopCalling={call.cooldownIncoming}
				/>
			)}

			{/* ── Active call screen ────────────────────────────────────── */}
			{(call.callStatus === 'connecting' || call.callStatus === 'connected') &&
				call.remotePeer && (
					<CallingScreen
						remotePeer={call.remotePeer}
						localStream={call.localStream}
						remoteStream={call.remoteStream}
						isVideoEnabled={call.isVideoEnabled}
						isAudioEnabled={call.isAudioEnabled}
						callDurationSeconds={callDuration}
						onToggleVideo={call.toggleVideo}
						onToggleAudio={call.toggleAudio}
						onHangUp={call.hangUp}
						onSwitchCamera={call.switchCamera}
						onSwitchMicrophone={call.switchMicrophone}
					/>
				)}
		</CallContext.Provider>
	);
}
