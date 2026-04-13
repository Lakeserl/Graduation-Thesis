'use client';

import {
	useMediaDevices,
	type UseMediaDevicesReturn,
} from '@/hooks/useMediaDevices';
import { createContext, useContext } from 'react';

// ─── Context ──────────────────────────────────────────────────────────────────

const MediaDevicesContext = createContext<UseMediaDevicesReturn | null>(null);

// ─── Provider ─────────────────────────────────────────────────────────────────

/**
 * Instantiates a **single** `useMediaDevices` hook at the top of the tree so
 * that every descendant shares the same device list, selected IDs, permission
 * state, and enabled-preference values.
 *
 * Mount this **above** any component that needs media-device information
 * (e.g. `SocketProvider`, `MediaControls`, debug page).
 */
export function MediaDevicesProvider({
	children,
}: {
	children: React.ReactNode;
}) {
	const devices = useMediaDevices();

	return (
		<MediaDevicesContext.Provider value={devices}>
			{children}
		</MediaDevicesContext.Provider>
	);
}

// ─── Consumer hook ────────────────────────────────────────────────────────────

/**
 * Returns the shared media-device state from `MediaDevicesProvider`.
 *
 * Drop-in replacement for `useMediaDevices()` — same return type, but every
 * consumer reads from the same singleton instance.
 */
export function useMediaDevicesContext(): UseMediaDevicesReturn {
	const ctx = useContext(MediaDevicesContext);
	if (!ctx) {
		throw new Error(
			'useMediaDevicesContext must be used inside MediaDevicesProvider'
		);
	}
	return ctx;
}
