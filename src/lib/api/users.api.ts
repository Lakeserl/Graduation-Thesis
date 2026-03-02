/**
 * Users API Client
 * Centralised functions for all user-related HTTP requests.
 * Import and call these instead of writing raw fetch() calls in hooks/components.
 */

// ─── GET ────────────────────────────────────────────────────────────────────

/** Fetch a single user by their ID. */
export async function getUser(userId: string) {
	const res = await fetch(`/api/users/${userId}`);
	return res.json();
}

// ─── POST ───────────────────────────────────────────────────────────────────

/** Sync the current Clerk user to the database. */
export async function syncUser() {
	const res = await fetch('/api/user/sync', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
	});
	return res;
}
