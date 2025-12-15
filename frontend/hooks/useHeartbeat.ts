'use client';

import { useEffect, useRef } from 'react';

/**
 * Hook that sends a heartbeat to the server every 2 minutes
 * to update the user's lastSeen timestamp
 */
export function useHeartbeat() {
	const intervalRef = useRef<NodeJS.Timeout | null>(null);

	const sendHeartbeat = async () => {
		try {
			await fetch('/api/heartbeat', {
				method: 'POST',
			});
		} catch (error) {
			console.error('Failed to send heartbeat:', error);
		}
	};

	useEffect(() => {
		// Send initial heartbeat
		sendHeartbeat();

		// Send heartbeat every 2 minutes (120000 ms)
		intervalRef.current = setInterval(
			() => {
				sendHeartbeat();
			},
			2 * 60 * 1000
		);

		// Cleanup on unmount
		return () => {
			if (intervalRef.current) {
				clearInterval(intervalRef.current);
			}
		};
	}, []);
}
