import {
	InternalServerErrorResponse,
	InvalidResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { currentUser } from '@clerk/nextjs/server';
import { FriendshipStatus } from '../../../../../../.prisma/generated';

interface RouteParams {
	userId: string;
}

/**
 * @route GET /api/friends/restriction
 * @desc Get friendshipstatus of the current user with other user
 * if blocked that user or being blocked by that user
 */
export async function GET(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId } = await params;
		if (!userId) return InvalidResponse('userId');

		// Check if the current user blocked the other user
		const straightlyStatus =
			await friendshipService.getFriendshipStatusStraightly(user.id, userId);
		if (straightlyStatus?.status === FriendshipStatus.BLOCKED)
			return Response({ status: FriendshipStatus.BLOCKED });

		// Check if the current user is blocked by the other user
		const isBlockedByThatUser = await friendshipService.isBlockedByThatUser(
			user.id,
			userId
		);
		if (isBlockedByThatUser)
			return Response({ status: FriendshipStatus.BE_BLOCKED });

		// Otherwise, return null as no restriction
		return Response({
			status: null,
		});
	} catch (err) {
		console.error(`Error in GET /api/friends/restriction:`, err);
		return InternalServerErrorResponse('Failed to fetch friend restrictions.');
	}
}
