import { MessageType } from '../../.prisma/generated';
import { BaseService } from './base.services';

class MessageService extends BaseService {
	async createMessage(data: {
		senderId: string;
		receiverId: string;
		content?: string;
		type: MessageType;
	}) {
		// Create the message
		const message = await this.prisma.message.create({
			data,
		});

		// Update or create conversation
		await this.updateConversation(data.senderId, data.receiverId, message.id);

		return message;
	}

	private async updateConversation(
		senderId: string,
		receiverId: string,
		latestMessageId: string
	) {
		// Ensure user1Id is always the smaller ID for consistency
		const [user1Id, user2Id] =
			senderId < receiverId ? [senderId, receiverId] : [receiverId, senderId];

		// Upsert conversation: create if doesn't exist, update if it does
		await this.prisma.conversation.upsert({
			where: {
				user1Id_user2Id: {
					user1Id,
					user2Id,
				},
			},
			create: {
				user1Id,
				user2Id,
				latestMessageId,
			},
			update: {
				latestMessageId,
			},
		});
	}

	async getMessagesBetweenUsers(
		user1Id: string,
		user2Id: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		const limit = options?.limit ?? 50;
		const skip = options?.skip ?? 0;

		return this.prisma.message.findMany({
			where: {
				OR: [
					{ senderId: user1Id, receiverId: user2Id },
					{ senderId: user2Id, receiverId: user1Id },
				],
			},
			orderBy: {
				createdAt: 'desc',
			},
			take: limit,
			skip: skip,
			include: {
				sender: {
					select: {
						userId: true,
					},
				},
				receiver: {
					select: {
						userId: true,
					},
				},
			},
		});
	}

	async retrieveConversation(
		userId: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		const limit = options?.limit ?? 50;
		const skip = options?.skip ?? 0;

		return this.prisma.conversation.findMany({
			where: {
				OR: [{ user1Id: userId }, { user2Id: userId }],
			},
			include: {
				user1: {
					select: {
						userId: true,
						email: true,
						firstName: true,
						lastName: true,
						avatar: true,
					},
				},
				user2: {
					select: {
						userId: true,
						email: true,
						firstName: true,
						lastName: true,
						avatar: true,
					},
				},
				latestMessage: {
					select: {
						id: true,
						content: true,
						type: true,
						createdAt: true,
						senderId: true,
					},
				},
			},
			orderBy: {
				updatedAt: 'desc',
			},
			take: limit,
			skip: skip,
		});
	}
}

export const messageService = new MessageService();
