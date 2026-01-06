import { FriendshipStatus } from '../../.prisma/generated';
import { BaseService } from './base.services';

class FriendshipService extends BaseService {
	get _() {
		return this.prisma.friendship;
	}

	getAcceptedFriends(
		userId: string,
		options?: {
			limit?: number;
			skip?: number;
		}
	) {
		const limit = options?.limit ?? 50;
		const skip = options?.skip ?? 0;

		return this._.findMany({
			where: {
				OR: [{ senderId: userId }, { receiverId: userId }],
				status: FriendshipStatus.ACCEPTED,
			},
			orderBy: {
				updatedAt: 'desc',
			},
			take: limit,
			skip: skip,
			include: {
				sender: {
					select: {
						userId: true,
						email: true,
						firstName: true,
						lastName: true,
						avatar: true,
					},
				},
				receiver: {
					select: {
						userId: true,
						email: true,
						firstName: true,
						lastName: true,
						avatar: true,
					},
				},
			},
		});
	}
}

export const friendshipService = new FriendshipService();
