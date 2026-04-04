'use client';

import { acceptVideoCall, cancelVideoCall, declineVideoCall } from '@/lib/api';
import { fullNameParser } from '@/lib/utilities';
import {
	disconnectSocket,
	initSocket,
	sendGateway,
} from '@/lib/utilities/socketClient';
import {
	CallIncomingData,
	CallOutgoingData,
	GatewayOpcode,
	ServerToClientPayload,
} from '@/websocket/protocol';
import { useAuth } from '@clerk/nextjs';
import {
	createContext,
	useCallback,
	useContext,
	useEffect,
	useRef,
	useState,
} from 'react';
import { Socket } from 'socket.io-client';
import { toast } from '../ui/display/Toast';
import { CallingNotification } from '../ui/features/CallingComponents/CallingNotification';
import { StartCalling } from '../ui/features/CallingComponents/StartCalling';

interface SocketContextValue {
	socket: Socket | null;
	incomingCall: CallIncomingData | null;
	outgoingCall: CallOutgoingData | null;
	setIncomingCall: (data: CallIncomingData | null) => void;
	setOutgoingCall: (data: CallOutgoingData | null) => void;
	/**
	 * Blocking from interaction with accept, reject, cancel buttons etc...
	 */
	setIsActingCall: (acting: boolean) => void;
	setIsHideCalling: (status: boolean) => void;
}

const SocketContext = createContext<SocketContextValue | null>(null);

export function SocketProvider({ children }: { children: React.ReactNode }) {
	const { getToken, isSignedIn } = useAuth();
	const [socket, setSocket] = useState<Socket | null>(null);
	const activeRef = useRef(true);
	const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
	// Handle incoming calls with a dedicated piece of state in the context
	// so it can be easily accessed by any component without prop drilling or Redux.
	const [incomingCall, setIncomingCall] = useState<CallIncomingData | null>(
		null
	);
	const [outgoingCall, setOutgoingCall] = useState<CallOutgoingData | null>(
		null
	);
	const [isActingCall, setIsActingCall] = useState(false);
	const [isHideCalling, setIsHideCalling] = useState(false);

	// Handle accepting an incoming call. This will be passed down to the CallingNotification
	const handleAcceptCall = useCallback(async () => {
		setIsActingCall(true);
		try {
			if (!socket?.id || !incomingCall) return;

			const res = await acceptVideoCall(
				incomingCall.caller.userId,
				incomingCall.callLogId,
				socket.id
			);
			const data = await res.json();
			if (!res.ok || !data.success) {
				throw new Error(data.message || 'Failed to accept video call');
			}
		} catch (error) {
			console.error(error);
			toast.error((error as Error)?.message);
		}
	}, [socket, incomingCall]);

	// Handle rejecting an incoming call. This will be passed down to the CallingNotification
	const handleRejectCall = useCallback(
		async (snooze?: number) => {
			setIsActingCall(true);
			try {
				if (!socket?.id || !incomingCall) return;

				const res = await declineVideoCall(
					incomingCall.caller.userId,
					incomingCall.callLogId,
					snooze
				);
				const data = await res.json();
				if (!res.ok || !data.success) {
					throw new Error(data.message || 'Failed to decline video call');
				}
			} catch (error) {
				console.error(error);
				toast.error((error as Error)?.message);
			}
		},
		[socket, incomingCall]
	);

	// Handle cancelling an outgoing call. This will be passed down to the StartCalling component
	const handleCancelCall = useCallback(async () => {
		setIsActingCall(true);
		try {
			if (!socket?.id || !outgoingCall) return;

			// We can reuse the declineVideoCall API for cancellation since the server handles them similarly
			const res = await cancelVideoCall(
				outgoingCall.callee.userId,
				outgoingCall.callLogId
			);
			const data = await res.json();
			if (!res.ok || !data.success) {
				throw new Error(data.message || 'Failed to cancel video call');
			}
		} catch (error) {
			console.error(error);
			toast.error((error as Error)?.message);
		}
	}, [socket, outgoingCall]);

	useEffect(() => {
		activeRef.current = true;

		if (!isSignedIn) {
			disconnectSocket();
			// Using queueMicrotask to ensure this runs
			// after any pending state updates in the caller
			queueMicrotask(() => setSocket(null));
			return;
		}

		const connect = async () => {
			try {
				const token = await getToken();
				if (!token || !activeRef.current) return;

				const s = initSocket(token);

				s.on('connect', () => {
					if (activeRef.current) {
						setSocket(s);
						console.log('[SocketContext] connected to gateway');
					}
				});

				s.on('gateway', (payload: ServerToClientPayload) => {
					if (payload.op === GatewayOpcode.HELLO) {
						const { heartbeatInterval } = payload.d;
						if (heartbeatRef.current) clearInterval(heartbeatRef.current);
						heartbeatRef.current = setInterval(() => {
							sendGateway({
								op: GatewayOpcode.HEARTBEAT,
								t: null,
								d: null,
							});
						}, heartbeatInterval);
					}
				});

				s.on('connect_error', (err) => {
					console.error('[SocketContext] connection error:', err.message);
				});

				s.on('disconnect', () => {
					if (heartbeatRef.current) {
						clearInterval(heartbeatRef.current);
						heartbeatRef.current = null;
					}
				});

				s.connect();
			} catch (err) {
				console.error('[SocketContext] failed to obtain Clerk token:', err);
			}
		};

		connect();

		return () => {
			activeRef.current = false;
			if (heartbeatRef.current) {
				clearInterval(heartbeatRef.current);
				heartbeatRef.current = null;
			}
			if (!isSignedIn) {
				setSocket(null);
			}
		};
	}, [isSignedIn, getToken]);

	// Disconnect on unmount
	useEffect(() => {
		return () => {
			if (heartbeatRef.current) {
				clearInterval(heartbeatRef.current);
				heartbeatRef.current = null;
			}
			disconnectSocket();
			setSocket(null);
		};
	}, []);

	return (
		<SocketContext.Provider
			value={{
				socket,
				incomingCall,
				outgoingCall,
				setIncomingCall,
				setOutgoingCall,
				setIsHideCalling,
				setIsActingCall,
			}}
		>
			<CallingNotification
				callerName={fullNameParser(
					incomingCall?.caller.firstName,
					incomingCall?.caller.lastName
				)}
				callerAvatar={incomingCall?.caller.avatar || ''}
				isOpen={!!incomingCall && !isHideCalling}
				isLoading={isActingCall}
				onReject={handleRejectCall}
				onAccept={handleAcceptCall}
				onSnooze={(minutes) => handleRejectCall(minutes)}
				onClose={() => {}}
			/>
			<StartCalling
				calleeName={fullNameParser(
					outgoingCall?.callee.firstName,
					outgoingCall?.callee.lastName
				)}
				calleeAvatar={outgoingCall?.callee.avatar || ''}
				isOpen={!!outgoingCall && !isHideCalling}
				isLoading={isActingCall}
				onEndCall={handleCancelCall}
				onClose={() => {}}
			/>
			{children}
		</SocketContext.Provider>
	);
}

export function useSocketContext(): SocketContextValue {
	const ctx = useContext(SocketContext);
	if (!ctx) {
		throw new Error('useSocketContext must be used inside SocketProvider');
	}
	return ctx;
}
