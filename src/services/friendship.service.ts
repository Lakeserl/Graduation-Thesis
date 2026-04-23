import { FriendshipStatus } from '../../.prisma/generated';
import { BaseService } from './base.services';

class FriendshipService extends BaseService {
	get _() {
		return this.prisma.friendship;
	}

	createFriendRequest(senderId: string, receiverId: string) {
		return this._.create({
			data: {
				senderId,
				receiverId,
				status: FriendshipStatus.PENDING,
			},
		});
	}

	isBlocked(userId: string, otherUserId: string) {
		return this._.findFirst({
			where: {
				OR: [
					{ senderId: userId, receiverId: otherUserId },
					{ senderId: otherUserId, receiverId: userId },
				],
				status: FriendshipStatus.BLOCKED,
			},
		});
	}

	isFriend(userId: string, otherUserId: string) {
		return this._.findFirst({
			where: {
				OR: [
					{ senderId: userId, receiverId: otherUserId },
					{ senderId: otherUserId, receiverId: userId },
				],
				status: FriendshipStatus.ACCEPTED,
			},
		});
	}

	isFriendRequestPending(userId: string, receiverId: string) {
		return this._.findFirst({
			where: {
				OR: [
					{ senderId: userId, receiverId: receiverId },
					{ senderId: receiverId, receiverId: userId },
				],
				status: FriendshipStatus.PENDING,
			},
		});
	}

	getFriendshipStatusById(id: string) {
		return this._.findUnique({
			where: {
				id,
			},
			select: {
				status: true,
				senderId: true,
				receiverId: true,
			},
		});
	}

	/**
	 * * Get friendship status between two users, returns null if no relationship exists
	 * * Also this will compare both directions of the relationship,
	 * so it doesn't matter who is the sender or receiver
	 */
	getFriendshipStatus(userId: string, otherUserId: string) {
		return this._.findFirst({
			where: {
				OR: [
					{ senderId: userId, receiverId: otherUserId },
					{ senderId: otherUserId, receiverId: userId },
				],
			},
			select: {
				id: true,
				status: true,
			},
		});
	}

	/**
	 * * Get friendship status between two users, returns null if no relationship exists
	 * * This will only check the relationship where userId is the sender and otherUserId is the receiver
	 * so it only checks one direction of the relationship,
	 * use this when you want to check if userId has sent a friend request to otherUserId
	 */
	getFriendshipStatusStraightly(userId: string, otherUserId: string) {
		return this._.findFirst({
			where: {
				senderId: userId,
				receiverId: otherUserId,
			},
			select: {
				id: true,
				status: true,
			},
		});
	}

	getPendingFriendRequests(userId: string) {
		return this._.findMany({
			where: {
				receiverId: userId,
				status: FriendshipStatus.PENDING,
			},
			select: {
				id: true,
				createdAt: true,
				sender: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
					},
				},
			},
		});
	}

	getSentFriendRequests(userId: string) {
		return this._.findMany({
			where: {
				senderId: userId,
				status: FriendshipStatus.PENDING,
			},
			select: {
				id: true,
				createdAt: true,
				receiver: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
					},
				},
			},
		});
	}

	getAcceptedFriends(
		userId: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		/* eslint-disable @typescript-eslint/no-unused-vars */
		const limit = options?.limit ?? 50;
		const skip = options?.skip ?? 0;

		return this._.findMany({
			where: {
				OR: [{ senderId: userId }, { receiverId: userId }],
				status: FriendshipStatus.ACCEPTED,
			},
			// take: limit,
			// skip: skip,
			include: {
				sender: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
					},
				},
				receiver: {
					select: {
						userId: true,
						firstName: true,
						lastName: true,
						avatar: true,
						bio: true,
					},
				},
			},
		});
	}

	doAcceptFriendRequestById(requestId: string) {
		return this._.update({
			where: {
				id: requestId,
			},
			data: {
				status: FriendshipStatus.ACCEPTED,
			},
		});
	}

	doRejectFriendRequestById(requestId: string) {
		return this._.delete({
			where: {
				id: requestId,
			},
		});
	}

	/**
	 * * Check if userId is blocked by otherUserId
	 */
	isBlockedByThatUser(userId: string, otherUserId: string) {
		return this._.findFirst({
			where: {
				senderId: otherUserId,
				receiverId: userId,
				status: FriendshipStatus.BLOCKED,
			},
		});
	}

	doBlockUser(userId: string, otherUserId: string) {
		return this.prisma.$transaction(async (tx) => {
			await tx.friendship.deleteMany({
				where: {
					OR: [
						{
							senderId: userId,
							receiverId: otherUserId,
							status: {
								in: [FriendshipStatus.PENDING, FriendshipStatus.ACCEPTED],
							},
						},
						{
							senderId: otherUserId,
							receiverId: userId,
							status: {
								in: [FriendshipStatus.PENDING, FriendshipStatus.ACCEPTED],
							},
						},
					],
				},
			});

			return tx.friendship.create({
				data: {
					senderId: userId,
					receiverId: otherUserId,
					status: FriendshipStatus.BLOCKED,
				},
			});
		});
	}

	doUnblockUser(userId: string, otherUserId: string) {
		return this._.deleteMany({
			where: {
				senderId: userId,
				receiverId: otherUserId,
				status: FriendshipStatus.BLOCKED,
			},
		});
	}
}

export const friendshipService = new FriendshipService();
