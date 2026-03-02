'use client';

import { useAuth } from '@clerk/nextjs';
import { useEffect, useRef, useState } from 'react';
import { Socket } from 'socket.io-client';
import { disconnectSocket, initSocket } from '../lib/utilities/socketClient';

/**
 * React hook that manages an authenticated Socket.IO connection.
 *
 * - Automatically obtains a fresh Clerk session token and connects when the
 *   user is signed in.
 * - Disconnects and cleans up when the user signs out or the component
 *   unmounts.
 *
 * Usage:
 *   const socket = useSocket();
 *   useEffect(() => {
 *     if (!socket) return;
 *     socket.on('some-event', handler);
 *     return () => { socket.off('some-event', handler); };
 *   }, [socket]);
 */
export function useSocket(): Socket | null {
	const { getToken, isSignedIn } = useAuth();
	const [socket, setSocket] = useState<Socket | null>(null);
	const activeRef = useRef(true);

	useEffect(() => {
		activeRef.current = true;

		if (!isSignedIn) {
			disconnectSocket();
			return;
		}

		const connect = async () => {
			try {
				// Clerk short-lived JWT — valid for 60 s by default
				const token = await getToken();
				if (!token || !activeRef.current) return;

				const s = initSocket(token);

				s.on('connect', () => {
					if (activeRef.current) setSocket(s);
				});

				s.on('connect_error', (err) => {
					console.error('[useSocket] connection error:', err.message);
				});

				s.connect();
			} catch (err) {
				console.error('[useSocket] failed to obtain Clerk token:', err);
			}
		};

		connect();

		return () => {
			activeRef.current = false;
			if (!isSignedIn) {
				setSocket(null);
			}
		};
	}, [isSignedIn, getToken]);

	// Disconnect on unmount
	useEffect(() => {
		return () => {
			disconnectSocket();
		};
	}, []);

	return socket;
}
