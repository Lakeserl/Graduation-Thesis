'use client';

import {
	disconnectSocket,
	initSocket,
	sendGateway,
} from '@/lib/utilities/socketClient';
import {
	CallIncomingData,
	GatewayOpcode,
	ServerToClientPayload,
} from '@/websocket/protocol';
import { useAuth } from '@clerk/nextjs';
import { createContext, useContext, useEffect, useRef, useState } from 'react';
import { Socket } from 'socket.io-client';

interface SocketContextValue {
	socket: Socket | null;
	incomingCall: CallIncomingData | null;
	setIncomingCall: (data: CallIncomingData | null) => void;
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
		<SocketContext.Provider value={{ socket, incomingCall, setIncomingCall }}>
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
