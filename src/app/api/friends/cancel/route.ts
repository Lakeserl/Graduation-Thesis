import {
	BadRequestResponse,
	ErrorResponse,
	InternalServerErrorResponse,
	NotFoundResponse,
	RequiredResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { dispatchFriendRequestCancel } from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';
import { FriendshipStatus } from '../../../../../.prisma/generated';

export async function POST(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const reqPayload = await request.json().catch((e) => e);
		if (reqPayload instanceof Error) return BadRequestResponse();
		const { requestId } = reqPayload;

		if (!requestId) return RequiredResponse('requestId');

		const friendshipStatus =
			await friendshipService.getFriendshipStatusById(requestId);

		if (
			!friendshipStatus ||
			friendshipStatus.status !== FriendshipStatus.PENDING
		)
			return NotFoundResponse('This friend request ID');

		// Only the sender can cancel — the sender is whoever is NOT the receiver
		if (friendshipStatus.receiverId === user.id)
			return ErrorResponse(
				new Error('You are not authorized to cancel this friend request.')
			);

		await friendshipService.doRejectFriendRequestById(requestId);

		// Notify the receiver that the sender cancelled the request
		dispatchFriendRequestCancel(friendshipStatus.receiverId, {
			requestId,
			userId: user.id,
		});

		return Response({
			message: 'Friend request cancelled successfully.',
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/cancel:`, err);
		return InternalServerErrorResponse('Failed to cancel friend request.');
	}
}
