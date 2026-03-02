import {
	BadRequestResponse,
	ErrorResponse,
	InternalServerErrorResponse,
	RequiredResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { dispatchFriendBlock } from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';
import { FriendshipStatus } from '../../../../../.prisma/generated';

export async function POST(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const reqPayload = await request.json().catch((e) => e);
		if (reqPayload instanceof Error) return BadRequestResponse();
		const { userId } = reqPayload;

		if (!userId) return RequiredResponse('userId');
		if (userId === user.id) return SelfActionNotAllowedResponse();

		const straightlyStatus =
			await friendshipService.getFriendshipStatusStraightly(user.id, userId);
		if (straightlyStatus?.status === FriendshipStatus.BLOCKED)
			return ErrorResponse(new Error('You have blocked this user.'));

		await friendshipService.doBlockUser(user.id, userId);

		// Notify the blocked user in real time
		dispatchFriendBlock(userId, { userId: user.id });

		return Response({
			message: 'User blocked successfully.',
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/blocks:`, err);
		return InternalServerErrorResponse('Failed to block user.');
	}
}
