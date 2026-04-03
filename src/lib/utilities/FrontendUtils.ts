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

export function fullNameParser(
	firstName?: string | null,
	lastName?: string | null
) {
	return `${firstName ?? ''} ${lastName ?? ''}`.trim();
}
