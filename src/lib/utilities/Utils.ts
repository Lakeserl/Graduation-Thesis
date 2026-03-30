/**
 * Represents the parsed metadata for a CALL message type.
 */
export type CallMetadata = {
	startedAt: string;
	endedAt: string | null;
	status:
		| 'CANCELLED'
		| 'MISSED'
		| 'ANSWERED'
		| 'DECLINED'
		| 'COMPLETED'
		| 'FAILED';
};

/**
 * Parses the `metadata` JSON string on a message object and returns it as T.
 * Returns null if metadata is absent, empty, or unparseable.
 */
export function messageMetadataResolvable<T>(message: {
	metadata: string;
}): T | null {
	try {
		if (!message.metadata) return null;
		return JSON.parse(message.metadata) as T;
	} catch {
		return null;
	}
}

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

export function penaltyDurationKey(callerId: string, receiverId: string) {
	return `${callerId}:${receiverId}`;
}
