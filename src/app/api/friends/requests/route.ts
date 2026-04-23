import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { currentUser } from '@clerk/nextjs/server';

/**
 * @route GET /api/friends/requests/sent
 * @desc Get all sent friend requests of the current user
 */
export async function GET() {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const pendingFriends = await friendshipService.getPendingFriendRequests(
			user.id
		);

		const mappedPendingFriends = pendingFriends.map((friend) => {
			return {
				requestId: friend.id,
				createdAt: friend.createdAt,
				...friend.sender,
			};
		});

		return Response({
			requests: mappedPendingFriends,
		});
	} catch (err) {
		console.error(`Error in GET /api/friends/requests:`, err);
		return InternalServerErrorResponse('Failed to fetch friend requests.');
	}
}
