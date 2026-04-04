/**
 * Messages API Client
 * Centralised functions for all message / conversation HTTP requests.
 * Import and call these instead of writing raw fetch() calls in hooks/components.
 */

// ─── GET ────────────────────────────────────────────────────────────────────

/** Fetch all conversations for the current user. */
export async function getConversations() {
	const res = await fetch('/api/messages');
	return res.json();
}

interface FindConversationsOptions {
	limit?: number;
	cursor?: number;
}

/** Search conversations by the other user's name. Supports cursor-based pagination for lazy loading. */
export async function findConversations(
	name: string,
	{ limit = 20, cursor = 0 }: FindConversationsOptions = {}
) {
	const params = new URLSearchParams({ name, limit: String(limit) });
	if (cursor > 0) params.set('cursor', String(cursor));
	const res = await fetch(`/api/messages/find?${params.toString()}`);
	return res.json();
}

interface GetMessagesOptions {
	limit?: number;
	cursor?: string | null;
}

/** Fetch messages between the current user and another user. Supports cursor-based pagination. */
export async function getMessages(
	otherUserId: string,
	{ limit = 50, cursor }: GetMessagesOptions = {}
) {
	const params = new URLSearchParams({ limit: String(limit) });
	if (cursor) params.set('cursor', cursor);

	const res = await fetch(`/api/messages/${otherUserId}?${params.toString()}`);
	return res.json();
}

// ─── POST ───────────────────────────────────────────────────────────────────

/** Send a message to another user. */
export async function sendMessage(
	otherUserId: string,
	content: string,
	type: string = 'TEXT'
) {
	const res = await fetch(`/api/messages/${otherUserId}`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ content, type }),
	});
	return res;
}

/** Request a video call with another user. */
export async function requestVideoCall(otherUserId: string, socketId: string) {
	const res = await fetch(`/api/messages/${otherUserId}/call`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ socketId }),
	});
	return res;
}

/** Accept a video call from another user. */
export async function acceptVideoCall(
	userId: string,
	callId: string,
	socketId: string
) {
	const res = await fetch(`/api/messages/${userId}/call/accept`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ callId, socketId }),
	});
	return res;
}

/**
 * Reject a video call from another user.
 *
 * @param snoozeDuration Optional duration (in minutes) to block the caller from sending new requests after rejection.
 */
export async function declineVideoCall(
	userId: string,
	callId: string,
	snoozeDuration?: number
) {
	const res = await fetch(`/api/messages/${userId}/call/decline`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ callId, penaltyDuration: snoozeDuration }),
	});
	return res;
}

/**
 * Cancel a video call request.
 */
export async function cancelVideoCall(userId: string, callId: string) {
	const res = await fetch(`/api/messages/${userId}/call/cancel`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
		body: JSON.stringify({ callId }),
	});
	return res;
}
