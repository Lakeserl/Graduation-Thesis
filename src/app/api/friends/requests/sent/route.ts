import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { currentUser } from '@clerk/nextjs/server';

/**
 * @route GET /api/friends/requests
 * @desc Get all received friend requests of the current user
 */
export async function GET() {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const sentFriendRequests = await friendshipService.getSentFriendRequests(
			user.id
		);

		const mappedSentFriendRequests = sentFriendRequests.map((friend) => {
			return {
				requestId: friend.id,
				createdAt: friend.createdAt,
				...friend.receiver,
			};
		});

		return Response({
			sent: mappedSentFriendRequests,
		});
	} catch (err) {
		console.error(`Error in GET /api/friends/requests:`, err);
		return InternalServerErrorResponse('Failed to fetch friend requests.');
	}
}
