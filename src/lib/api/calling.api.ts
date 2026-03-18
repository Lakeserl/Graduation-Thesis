/**
 * Calling API Client
 *
 * Only the initiation goes through HTTP (requires auth + friend check + DB).
 * Accept, reject, end, and cooldown are handled via WebSocket.
 */

/** Initiate a video call to another user. */
export async function initiateCall(receiverId: string) {
	const res = await fetch(`/api/messages/${receiverId}/call`, {
		method: 'POST',
		headers: { 'Content-Type': 'application/json' },
	});
	return res;
}
