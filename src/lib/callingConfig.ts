'use client';

import { useCallback, useEffect, useState } from 'react';

// ─── Storage key prefix ───────────────────────────────────────────────────────

const PREFIX = 'calling_cfg__';

// ─── Config keys ──────────────────────────────────────────────────────────────

export const CALLING_CFG_KEYS = {
	/** Overlay landmark detection on the local video feed. */
	LANDMARK_DETECTION_ENABLED: `${PREFIX}landmark_detection_enabled`,
	/** Show a second preview window dedicated to the landmark-annotated feed. */
	LANDMARK_PREVIEW_ENABLED: `${PREFIX}landmark_preview_enabled`,
} as const;

// ─── Shape ────────────────────────────────────────────────────────────────────

export interface CallingConfig {
	landmarkDetectionEnabled: boolean;
	landmarkPreviewEnabled: boolean;
}

// ─── Defaults ─────────────────────────────────────────────────────────────────
// Used whenever a key has never been written to localStorage.

export const CALLING_CONFIG_DEFAULTS: CallingConfig = {
	landmarkDetectionEnabled: false,
	landmarkPreviewEnabled: false,
};

// ─── Low-level helpers ────────────────────────────────────────────────────────

function readBool(key: string, fallback: boolean): boolean {
	try {
		const raw = localStorage.getItem(key);
		if (raw === null) return fallback;
		return raw === 'true';
	} catch {
		return fallback;
	}
}

function writeBool(key: string, value: boolean): void {
	try {
		localStorage.setItem(key, String(value));
	} catch {
		// Private-mode / quota exceeded — silently ignore
	}
}

// ─── Full config reader ───────────────────────────────────────────────────────

/**
 * Read the full calling config from localStorage, falling back to defaults for
 * any key that hasn't been written yet.
 *
 * Safe to call outside of React (e.g. in plain utility functions).
 */
export function readCallingConfig(): CallingConfig {
	return {
		landmarkDetectionEnabled: readBool(
			CALLING_CFG_KEYS.LANDMARK_DETECTION_ENABLED,
			CALLING_CONFIG_DEFAULTS.landmarkDetectionEnabled
		),
		landmarkPreviewEnabled: readBool(
			CALLING_CFG_KEYS.LANDMARK_PREVIEW_ENABLED,
			CALLING_CONFIG_DEFAULTS.landmarkPreviewEnabled
		),
	};
}

// ─── Per-key writer ───────────────────────────────────────────────────────────

/**
 * Write a single boolean entry to the calling config.
 * Dispatches a `calling-config-change` custom event on `window` so that
 * `useCallingConfig` hooks in other components re-sync automatically.
 */
export function writeCallingConfigBool(key: string, value: boolean): void {
	writeBool(key, value);
	try {
		window.dispatchEvent(
			new CustomEvent('calling-config-change', { detail: { key, value } })
		);
	} catch {
		// SSR / non-browser environments
	}
}

// ─── React hook ───────────────────────────────────────────────────────────────

/**
 * Reactive hook that returns the full calling config and a setter.
 * Re-renders whenever any config value changes (even from another component).
 *
 * @example
 * ```tsx
 * const { config, setConfig } = useCallingConfig();
 * if (config.landmarkDetectionEnabled) { ... }
 * ```
 */
export function useCallingConfig() {
	const [config, setConfigState] = useState<CallingConfig>(() =>
		typeof window !== 'undefined'
			? readCallingConfig()
			: CALLING_CONFIG_DEFAULTS
	);

	// Sync when another component calls writeCallingConfigBool
	useEffect(() => {
		const handler = () => setConfigState(readCallingConfig());
		window.addEventListener('calling-config-change', handler);
		return () => window.removeEventListener('calling-config-change', handler);
	}, []);

	const setConfig = useCallback(
		<K extends keyof CallingConfig>(key: K, value: CallingConfig[K]) => {
			// Resolve the localStorage key from the camelCase field name
			const lsKey = camelToLsKey(key);
			if (typeof value === 'boolean') {
				writeCallingConfigBool(lsKey, value);
			}
			// Optimistically update local state immediately
			setConfigState((prev) => ({ ...prev, [key]: value }));
		},
		[]
	);

	return { config, setConfig };
}

// ─── Internal helper ──────────────────────────────────────────────────────────

const CAMEL_TO_LS: Record<keyof CallingConfig, string> = {
	landmarkDetectionEnabled: CALLING_CFG_KEYS.LANDMARK_DETECTION_ENABLED,
	landmarkPreviewEnabled: CALLING_CFG_KEYS.LANDMARK_PREVIEW_ENABLED,
};

function camelToLsKey(key: keyof CallingConfig): string {
	return CAMEL_TO_LS[key];
}
