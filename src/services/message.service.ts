import { MessageType } from '../../.prisma/generated';
import { BaseService } from './base.services';
import { conversationService } from './conversation.service';

class MessageService extends BaseService {
	get _() {
		return this.prisma.message;
	}

	static messageSelection = {
		id: true,
		content: true,
		type: true,
		senderId: true,
		createdAt: true,
		callLog: {
			select: {
				startedAt: true,
				endedAt: true,
				status: true,
			},
		},
	};

	async createMessage(data: {
		senderId: string;
		receiverId: string;
		content?: string;
		type: MessageType;
	}) {
		const newMessage = await this._.create({
			data,
			select: {
				id: true,
				createdAt: true,
			},
		});

		await conversationService.syncConversation(
			data.senderId,
			data.receiverId,
			newMessage.id
		);

		return newMessage;
	}

	async createCallMessage(data: {
		senderId: string;
		receiverId: string;
		callLogId: string;
	}) {
		const newMessage = await this._.create({
			data: {
				...data,
				type: 'CALL',
			},
			select: {
				id: true,
				createdAt: true,
			},
		});

		await conversationService.syncConversation(
			data.senderId,
			data.receiverId,
			newMessage.id
		);

		return newMessage;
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

		return this._.findMany({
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
			select: MessageService.messageSelection,
		});
	}

	async getMessagesBetweenUsersByCursor(
		user1Id: string,
		user2Id: string,
		options?: {
			limit?: number;
			cursor?: string;
		}
	) {
		const limit = options?.limit ?? 50;
		const cursor = options?.cursor;

		const whereCondition = {
			OR: [
				{ senderId: user1Id, receiverId: user2Id },
				{ senderId: user2Id, receiverId: user1Id },
			],
		};

		return this._.findMany({
			where: cursor
				? {
						AND: [
							whereCondition,
							{
								createdAt: {
									lt: (
										await this._.findUnique({
											where: { id: cursor },
											select: { createdAt: true },
										})
									)?.createdAt,
								},
							},
						],
					}
				: whereCondition,
			orderBy: { createdAt: 'desc' },
			take: limit,
			select: MessageService.messageSelection,
		});
	}
}

export const messageService = new MessageService();
export { MessageService };
