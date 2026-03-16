import { normalizeUserIds } from '@/lib/utilities';
import { BaseService } from './base.services';

class ConversationService extends BaseService {
	get _() {
		return this.prisma.conversation;
	}

	async syncConversation(
		user1Id: string,
		user2Id: string,
		lastMessageId: string
	) {
		const [_user1Id, _user2Id] = normalizeUserIds(user1Id, user2Id);

		const newConversation = await this._.upsert({
			where: {
				user1Id_user2Id: {
					user1Id: _user1Id,
					user2Id: _user2Id,
				},
			},
			update: {
				lastMessageId: lastMessageId,
			},
			create: {
				user1Id: _user1Id,
				user2Id: _user2Id,
				lastMessageId: lastMessageId,
			},
		});

		return newConversation;
	}

	async getConversations(
		userId: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		const limit = options?.limit ?? 20;
		const skip = options?.skip ?? 0;

		return this.prisma.conversation.findMany({
			where: {
				OR: [{ user1Id: userId }, { user2Id: userId }],
			},
			orderBy: {
				updatedAt: 'desc',
			},
			take: limit,
			skip: skip,
			include: {
				user1: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
						lastSeen: true,
					},
				},
				user2: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
						lastSeen: true,
					},
				},
				lastMessage: {
					select: {
						id: true,
						type: true,
						content: true,
						createdAt: true,
						senderId: true,
					},
				},
			},
		});
	}

	async findConversationsByName(
		userId: string,
		name: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		const limit = options?.limit ?? 20;
		const skip = options?.skip ?? 0;

		const nameFilter = [
			{ firstName: { contains: name, mode: 'insensitive' as const } },
			{ lastName: { contains: name, mode: 'insensitive' as const } },
		];

		return this.prisma.conversation.findMany({
			where: {
				OR: [
					{
						user1Id: userId,
						user2: { OR: nameFilter },
					},
					{
						user2Id: userId,
						user1: { OR: nameFilter },
					},
				],
			},
			orderBy: {
				updatedAt: 'desc',
			},
			take: limit,
			skip: skip,
			include: {
				user1: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
						lastSeen: true,
					},
				},
				user2: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
						lastSeen: true,
					},
				},
				lastMessage: {
					select: {
						id: true,
						type: true,
						content: true,
						createdAt: true,
						senderId: true,
					},
				},
			},
		});
	}
}

export const conversationService = new ConversationService();
