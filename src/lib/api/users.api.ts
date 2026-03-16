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

/** Search users by name or email. Returns users not necessarily in the friend list. */
export async function searchUsers(q: string, limit: number = 20) {
	const params = new URLSearchParams({ q, limit: String(limit) });
	const res = await fetch(`/api/users/search?${params.toString()}`);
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
