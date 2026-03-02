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
	return res.json();
}
