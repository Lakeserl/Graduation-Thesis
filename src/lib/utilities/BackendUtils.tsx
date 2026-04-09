import { CallStatus, MessageType } from '../../../.prisma/generated';

// Maps raw message data to a format suitable for frontend consumption
export function MessageDataMapper(
	userId: string,
	message: {
		id: string;
		content: string | null;
		type: MessageType;
		createdAt: Date;
		senderId: string;
		callLog?: {
			startedAt: Date;
			endedAt: Date | null;
			status: CallStatus;
		} | null;
	} | null
) {
	if (!message) return null;

	const obj = {
		id: message.id,
		content: message.content,
		type: message.type,
		createdAt: message.createdAt,
		sentByUser: message.senderId === userId,
		metadata: '',
	};

	if (message.type === 'CALL' && message.callLog) {
		obj.metadata = JSON.stringify({
			startedAt: message.callLog.startedAt,
			endedAt: message.callLog.endedAt,
			status: message.callLog?.status,
		});
	}

	return obj;
}

// Maps raw user data to a format suitable for frontend consumption
export function UserDataMapper(user: {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
	bio: string | null;
}) {
	return {
		userId: user.userId,
		firstName: user.firstName,
		lastName: user.lastName,
		avatar: user.avatar,
		bio: user.bio,
	};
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
