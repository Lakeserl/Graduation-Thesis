/**
 * Friends API Client
 * Centralised functions for all friend-related HTTP requests.
 * Import and call these instead of writing raw fetch() calls in hooks/components.
 */

// ─── GET ────────────────────────────────────────────────────────────────────

/** Fetch all pending friend requests received by the current user. */
export async function getFriendRequests() {
	const res = await fetch('/api/friends/requests');
	return res.json();
}

/** Fetch all accepted friends of the current user. */
export async function getFriends() {
	const res = await fetch('/api/friends');
	return res.json();
}

/** Fetch all friend requests sent by the current user. */
export async function getSentFriendRequests() {
	const res = await fetch('/api/friends/requests/sent');
	return res.json();
}

// ─── POST ───────────────────────────────────────────────────────────────────

/** Send a friend request to a user. */
export async function sendFriendRequest(userId: string) {
	const res = await fetch('/api/friends/request', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ userId }),
	});
	return res;
}

/** Accept an incoming friend request. */
export async function acceptFriendRequest(requestId: string) {
	const res = await fetch('/api/friends/accept', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ requestId }),
	});
	return res;
}

/** Reject / decline an incoming friend request. */
export async function rejectFriendRequest(requestId: string) {
	const res = await fetch('/api/friends/reject', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ requestId }),
	});
	return res;
}

/** Cancel a friend request that the current user sent. */
export async function cancelFriendRequest(requestId: string) {
	const res = await fetch('/api/friends/cancel', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ requestId }),
	});
	return res;
}

/** Remove an existing friend. */
export async function removeFriend(userId: string) {
	const res = await fetch('/api/friends/remove', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ userId }),
	});
	return res;
}

/** Block an user. */
export async function blockUser(userId: string) {
	const res = await fetch('/api/friends/blocks', {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ userId }),
	});
	return res;
}

// ─── RESTRICTION ─────────────────────────────────────────────────────────────

/**
 * Check the block restriction between the current user and another user.
 * Returns `{ data: { status: 'BLOCKED' | 'BE_BLOCKED' | null } }`.
 */
export async function getRestriction(userId: string) {
	const res = await fetch(`/api/friends/${userId}/restriction`);
	return res.json();
}

/** Unblock a previously blocked user. */
export async function unblockUser(userId: string) {
	const res = await fetch(`/api/friends/blocks/${userId}`, {
		method: 'DELETE',
	});
	return res;
}
