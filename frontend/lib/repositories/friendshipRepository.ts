import { prisma } from '../db';
import { FriendshipStatus } from '@prisma/client';

/**
 * Friendship Repository
 * Handles all database operations related to friendships/friend requests
 */
export class FriendshipRepository {
	/**
	 * Find a friendship between two users
	 */
	static async findBetweenUsers(userId1: string, userId2: string) {
		return await prisma.friendship.findFirst({
			where: {
				OR: [
					{ senderId: userId1, receiverId: userId2 },
					{ senderId: userId2, receiverId: userId1 },
				],
			},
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
	 * Find friendship by ID
	 */
	static async findById(id: string) {
		return await prisma.friendship.findUnique({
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
	 * Get all accepted friends for a user with their latest messages
	 */
	static async getAcceptedFriends(userId: string) {
		const friendships = await prisma.friendship.findMany({
			where: {
				OR: [{ senderId: userId }, { receiverId: userId }],
				status: FriendshipStatus.ACCEPTED,
			},
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
						fullName: true,
						lastSeen: true,
					},
				},
				receiver: {
					select: {
						id: true,
						username: true,
						avatar: true,
						fullName: true,
						lastSeen: true,
					},
				},
			},
			orderBy: {
				updatedAt: 'desc',
			},
		});

		// Get the latest message for each friend
		const friendshipsWithMessages = await Promise.all(
			friendships.map(async (friendship) => {
				const friendId =
					friendship.senderId === userId
						? friendship.receiverId
						: friendship.senderId;

				// Get the most recent message between the user and this friend
				const latestMessage = await prisma.message.findFirst({
					where: {
						OR: [
							{ senderId: userId, receiverId: friendId },
							{ senderId: friendId, receiverId: userId },
						],
					},
					orderBy: {
						createdAt: 'desc',
					},
					select: {
						content: true,
						type: true,
						createdAt: true,
						senderId: true,
					},
				});

				return {
					...friendship,
					latestMessage,
				};
			})
		);

		// Sort by latest message timestamp if available, otherwise by updatedAt
		return friendshipsWithMessages.sort((a, b) => {
			const aTime = a.latestMessage
				? new Date(a.latestMessage.createdAt).getTime()
				: new Date(a.updatedAt).getTime();
			const bTime = b.latestMessage
				? new Date(b.latestMessage.createdAt).getTime()
				: new Date(b.updatedAt).getTime();
			return bTime - aTime;
		});
	}

	/**
	 * Get pending friend requests received by a user (with pagination)
	 */
	static async getPendingRequests(
		userId: string,
		options?: {
			limit?: number;
			cursor?: Date;
		}
	) {
		const limit = options?.limit || 20;

		const friendRequests = await prisma.friendship.findMany({
			where: {
				receiverId: userId,
				status: FriendshipStatus.PENDING,
				...(options?.cursor && {
					createdAt: {
						lt: options.cursor,
					},
				}),
			},
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
						fullName: true,
					},
				},
			},
			orderBy: {
				createdAt: 'desc',
			},
			take: limit + 1,
		});

		const hasMore = friendRequests.length > limit;
		const requests = hasMore ? friendRequests.slice(0, limit) : friendRequests;
		const nextCursor = hasMore ? requests[requests.length - 1].createdAt : null;

		return {
			requests,
			hasMore,
			nextCursor,
		};
	}

	/**
	 * Get blocked users
	 */
	static async getBlockedUsers(userId: string) {
		return await prisma.friendship.findMany({
			where: {
				senderId: userId,
				status: FriendshipStatus.BLOCKED,
			},
			include: {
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
	 * Create a friend request
	 */
	static async createFriendRequest(senderId: string, receiverId: string) {
		return await prisma.friendship.create({
			data: {
				senderId,
				receiverId,
				status: FriendshipStatus.PENDING,
			},
		});
	}

	/**
	 * Accept a friend request
	 */
	static async acceptFriendRequest(friendshipId: string) {
		return await prisma.friendship.update({
			where: { id: friendshipId },
			data: {
				status: FriendshipStatus.ACCEPTED,
				updatedAt: new Date(),
			},
		});
	}

	/**
	 * Reject/delete a friend request
	 */
	static async rejectFriendRequest(friendshipId: string) {
		return await prisma.friendship.delete({
			where: { id: friendshipId },
		});
	}

	/**
	 * Block a user
	 */
	static async blockUser(blockerId: string, blockedUserId: string) {
		// Delete any existing friendship
		await prisma.friendship.deleteMany({
			where: {
				OR: [
					{ senderId: blockerId, receiverId: blockedUserId },
					{ senderId: blockedUserId, receiverId: blockerId },
				],
			},
		});

		// Create blocked relationship
		return await prisma.friendship.create({
			data: {
				senderId: blockerId,
				receiverId: blockedUserId,
				status: FriendshipStatus.BLOCKED,
			},
		});
	}

	/**
	 * Unblock a user - only the blocker can unblock
	 */
	static async unblockUser(userId: string, friendshipId: string) {
		// Find the blocked relationship
		const friendship = await prisma.friendship.findUnique({
			where: { id: friendshipId },
		});

		if (!friendship) {
			throw new Error('Blocked relationship not found');
		}

		if (friendship.status !== FriendshipStatus.BLOCKED) {
			throw new Error('This is not a blocked relationship');
		}

		// Only the blocker (senderId) can unblock
		if (friendship.senderId !== userId) {
			throw new Error('Only the blocker can unblock this user');
		}

		// Delete the blocked relationship
		return await prisma.friendship.delete({
			where: { id: friendshipId },
		});
	}

	/**
	 * Remove a friend - either party can remove the friendship
	 */
	static async removeFriend(userId: string, friendshipId: string) {
		// Find the friendship
		const friendship = await prisma.friendship.findUnique({
			where: { id: friendshipId },
		});

		if (!friendship) {
			throw new Error('Friendship not found');
		}

		if (friendship.status !== FriendshipStatus.ACCEPTED) {
			throw new Error('This is not an accepted friendship');
		}

		// Make sure the user is part of this friendship
		if (friendship.senderId !== userId && friendship.receiverId !== userId) {
			throw new Error('You are not part of this friendship');
		}

		// Delete the friendship
		return await prisma.friendship.delete({
			where: { id: friendshipId },
		});
	}

	/**
	 * Delete all friendships between two users
	 */
	static async deleteAllBetweenUsers(userId1: string, userId2: string) {
		return await prisma.friendship.deleteMany({
			where: {
				OR: [
					{ senderId: userId1, receiverId: userId2 },
					{ senderId: userId2, receiverId: userId1 },
				],
			},
		});
	}
}
