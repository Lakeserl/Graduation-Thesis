/**
 * * Normalizes two user IDs by sorting them lexicographically.
 * * This ensures a consistent order for operations like message
 * retrieval between two users, regardless of who is the sender or receiver.
 */
export function normalizeUserIds(
	userId1: string,
	userId2: string
): [string, string] {
	return userId1 < userId2 ? [userId1, userId2] : [userId2, userId1];
}
