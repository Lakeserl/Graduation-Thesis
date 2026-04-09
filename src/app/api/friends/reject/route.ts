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
import { dispatchFriendRequestReject } from '@/websocket/gateway';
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
		// Check for both non-existence and non-pending status of the friend request
		if (
			!friendshipStatus ||
			friendshipStatus.status !== FriendshipStatus.PENDING
		)
			return NotFoundResponse('This friend request ID');

		if (friendshipStatus.receiverId !== user.id)
			return ErrorResponse(
				new Error('You are not authorized to reject this friend request.')
			);

		await friendshipService.doRejectFriendRequestById(requestId);

		// Notify the original sender that their request was rejected
		dispatchFriendRequestReject(friendshipStatus.senderId, {
			requestId,
			userId: user.id,
		});

		return Response({
			message: 'Friend request rejected successfully.',
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/reject:`, err);
		return InternalServerErrorResponse('Failed to reject friend request.');
	}
}
