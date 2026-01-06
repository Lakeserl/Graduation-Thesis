import { MessageType } from '../../../.prisma/generated';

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
