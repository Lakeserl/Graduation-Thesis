'use client';

import { createContext, useContext, useEffect, useState } from 'react';
import { io, Socket } from 'socket.io-client';
import { useAuth } from './auth-context';

interface SocketContextType {
	socket: Socket | null;
	isConnected: boolean;
}

const SocketContext = createContext<SocketContextType>({
	socket: null,
	isConnected: false,
});

export function SocketProvider({ children }: { children: React.ReactNode }) {
	const [socket, setSocket] = useState<Socket | null>(null);
	const [isConnected, setIsConnected] = useState(false);
	const { user } = useAuth();

	useEffect(() => {
		if (!user) {
			// Cleanup socket on logout
			if (socket) {
				socket.disconnect();
			}
			return;
		}

		// Initialize Socket.IO connection to local server
		const socketInstance = io('http://localhost:3000', {
			transports: ['websocket', 'polling'],
		});

		socketInstance.on('connect', () => {
			console.log('Socket.IO connected:', socketInstance.id);
			setIsConnected(true);
			// Notify server of user connection
			socketInstance.emit('user-connected', user.id);
		});

		socketInstance.on('disconnect', () => {
			console.log('Socket.IO disconnected');
			setIsConnected(false);
		});

		socketInstance.on('connect_error', (error) => {
			console.error('Socket.IO connection error:', error);
			setIsConnected(false);
		});

		setSocket(socketInstance);

		return () => {
			socketInstance.disconnect();
		};
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [user?.id]);

	return (
		<SocketContext.Provider value={{ socket, isConnected }}>
			{children}
		</SocketContext.Provider>
	);
}

export function useSocket() {
	const context = useContext(SocketContext);
	if (context === undefined) {
		throw new Error('useSocket must be used within a SocketProvider');
	}
	return context;
}
