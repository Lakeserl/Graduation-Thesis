/**
 * Deepgram API Client
 * Centralised functions for all Deepgram-related HTTP requests.
 * Import and call these instead of writing raw fetch() calls in hooks/components.
 */

// ─── GET ────────────────────────────────────────────────────────────────────

/** Fetch the Deepgram API key for the current user. */
export function getDeepgramAPIKey() {
	return fetch('/api/deepgram/token', { cache: 'no-store' });
}
