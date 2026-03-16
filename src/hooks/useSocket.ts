'use client';

import { useAuth } from '@clerk/nextjs';
import { useEffect, useRef, useState } from 'react';
import { Socket } from 'socket.io-client';
import { disconnectSocket, initSocket } from '../lib/utilities/socketClient';
import { GatewayOpcode, ServerPayload } from '../websocket/protocol';

/**
 * React hook that manages an authenticated Socket.IO connection and handles
 * the low-level gateway protocol (HELLO → heartbeat loop → HEARTBEAT_ACK).
 *
 * Returns the connected Socket so callers can subscribe to 'gateway' events:
 *
 *   const socket = useSocket();
 *   useEffect(() => {
 *     if (!socket) return;
 *     const handler = (payload: ServerPayload) => { ... };
 *     socket.on('gateway', handler);
 *     return () => { socket.off('gateway', handler); };
 *   }, [socket]);
 */
export function useSocket(): Socket | null {
	const { getToken, isSignedIn } = useAuth();
	const [socket, setSocket] = useState<Socket | null>(null);
	const activeRef = useRef(true);
	const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);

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
				// Clerk short-lived JWT — valid for 60 s by default
				const token = await getToken();
				if (!token || !activeRef.current) return;

				const s = initSocket(token);

				s.on('connect', () => {
					if (activeRef.current) {
						setSocket(s);
						console.log('[useSocket] connected to gateway');
					}
				});

				// ── Protocol handler ─────────────────────────────────────────
				s.on('gateway', (payload: ServerPayload) => {
					// HELLO → start heartbeat loop
					if (payload.op === GatewayOpcode.HELLO) {
						const { heartbeatInterval } = payload.d;

						// Clear any previous timer
						if (heartbeatRef.current) clearInterval(heartbeatRef.current);

						heartbeatRef.current = setInterval(() => {
							s.emit('gateway', {
								op: GatewayOpcode.HEARTBEAT,
								t: null,
								d: null,
							});
						}, heartbeatInterval);
					}
					// HEARTBEAT_ACK is a no-op here; add latency tracking if needed
				});
				// ─────────────────────────────────────────────────────────────

				s.on('connect_error', (err) => {
					console.error('[useSocket] connection error:', err.message);
				});

				s.on('disconnect', () => {
					if (heartbeatRef.current) {
						clearInterval(heartbeatRef.current);
						heartbeatRef.current = null;
					}
				});

				s.connect();
			} catch (err) {
				console.error('[useSocket] failed to obtain Clerk token:', err);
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

	return socket;
}
