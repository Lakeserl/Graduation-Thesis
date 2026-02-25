import { MessageType } from '../../../.prisma/generated';

// Maps raw message data to a format suitable for frontend consumption
export function MessageDataMapper(
	userId: string,
	message: {
		id: string;
		content: string | null;
		type: MessageType;
		createdAt: Date;
		senderId: string;
	} | null
) {
	if (!message) return null;

	return {
		id: message.id,
		content: message.content,
		type: message.type,
		createdAt: message.createdAt,
		sentByUser: message.senderId === userId,
	};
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
