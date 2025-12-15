import { prisma } from '../db';

/**
 * Message Repository
 * Handles all database operations related to messages
 */
export class MessageRepository {
	/**
	 * Get messages between two users
	 */
	static async getMessagesBetweenUsers(
		userId1: string,
		userId2: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		return await prisma.message.findMany({
			where: {
				OR: [
					{ senderId: userId1, receiverId: userId2 },
					{ senderId: userId2, receiverId: userId1 },
				],
			},
			orderBy: {
				createdAt: 'desc',
			},
			take: options?.limit || 50,
			skip: options?.skip || 0,
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
				receiver: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
			},
		});
	}

	/**
	 * Get a single message by ID
	 */
	static async findById(id: string) {
		return await prisma.message.findUnique({
			where: { id },
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
				receiver: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
			},
		});
	}

	/**
	 * Create a new message
	 */
	static async create(data: {
		senderId: string;
		receiverId: string;
		content?: string;
		type: 'TEXT' | 'VIDEO' | 'SIGN_LANGUAGE';
		videoUrl?: string;
	}) {
		return await prisma.message.create({
			data,
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
				receiver: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
			},
		});
	}

	/**
	 * Mark messages as read
	 */
	static async markAsRead(messageIds: string[]) {
		return await prisma.message.updateMany({
			where: {
				id: {
					in: messageIds,
				},
			},
			data: {
				isRead: true,
			},
		});
	}

	/**
	 * Get unread message count for a user
	 */
	static async getUnreadCount(userId: string) {
		return await prisma.message.count({
			where: {
				receiverId: userId,
				isRead: false,
			},
		});
	}

	/**
	 * Get unread messages between two users
	 */
	static async getUnreadMessagesBetweenUsers(
		receiverId: string,
		senderId: string
	) {
		return await prisma.message.findMany({
			where: {
				receiverId,
				senderId,
				isRead: false,
			},
		});
	}

	/**
	 * Delete a message
	 */
	static async delete(id: string) {
		return await prisma.message.delete({
			where: { id },
		});
	}

	/**
	 * Delete all messages between two users
	 */
	static async deleteAllBetweenUsers(userId1: string, userId2: string) {
		return await prisma.message.deleteMany({
			where: {
				OR: [
					{ senderId: userId1, receiverId: userId2 },
					{ senderId: userId2, receiverId: userId1 },
				],
			},
		});
	}
}
