'use client';

import { useEffect, useRef, useState, useCallback } from 'react';
import { io, Socket } from 'socket.io-client';
import msgpack from 'msgpack-lite';

interface UseWebSocketOptions {
	url: string;
	userId: string;
	roomId: string;
	onMessage?: (data: unknown) => void;
	onSignLanguage?: (data: unknown) => void;
}

export function useWebSocket({
	url,
	userId,
	roomId,
	onMessage,
	onSignLanguage,
}: UseWebSocketOptions) {
	const socketRef = useRef<Socket | null>(null);
	const [isConnected, setIsConnected] = useState(false);
	const [error, setError] = useState<string | null>(null);

	useEffect(() => {
		// Connect to WebSocket server
		const socket = io(url, {
			transports: ['websocket'],
			query: { userId, roomId },
		});

		socket.on('connect', () => {
			console.log('WebSocket connected');
			setIsConnected(true);
			setError(null);
		});

		socket.on('disconnect', () => {
			console.log('WebSocket disconnected');
			setIsConnected(false);
		});

		socket.on('error', (err) => {
			console.error('WebSocket error:', err);
			setError('Connection error');
		});

		socket.on('message', (data) => {
			if (onMessage) {
				onMessage(data);
			}
		});

		// Handle msgpack-encoded sign language data
		socket.on('sign-language', (packedData: ArrayBuffer | Buffer) => {
			if (onSignLanguage) {
				try {
					const data = msgpack.decode(new Uint8Array(packedData));
					onSignLanguage(data);
				} catch (err) {
					console.error('Failed to decode msgpack data:', err);
				}
			}
		});

		socketRef.current = socket;

		return () => {
			socket.disconnect();
		};
	}, [url, userId, roomId, onMessage, onSignLanguage]);

	const sendLandmarks = useCallback(
		(landmarks: number[][]) => {
			if (socketRef.current && isConnected) {
				// Encode landmarks with msgpack for efficient transmission
				const packedData = msgpack.encode({
					landmarks,
					userId,
					roomId,
					timestamp: Date.now(),
				});
				socketRef.current.emit('landmarks', packedData);
			}
		},
		[isConnected, userId, roomId]
	);

	const sendMessage = useCallback(
		(message: string) => {
			if (socketRef.current && isConnected) {
				socketRef.current.emit('message', { message, userId, roomId });
			}
		},
		[isConnected, userId, roomId]
	);

	return {
		isConnected,
		error,
		sendLandmarks,
		sendMessage,
	};
}
