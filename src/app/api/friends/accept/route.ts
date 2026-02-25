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

		if (friendshipStatus.receiverId !== user.id)
			return ErrorResponse(
				new Error('You are not authorized to accept this friend request.')
			);

		if (friendshipStatus?.status === FriendshipStatus.PENDING)
			return ErrorResponse(
				new Error('A friend request is already pending between these users.')
			);
		if (friendshipStatus?.status === FriendshipStatus.BLOCKED)
			return ErrorResponse(
				new Error('You are blocked by this user or have blocked this user.')
			);

		await friendshipService.doAcceptFriendRequestById(requestId);

		return Response({
			message: 'Friend request accepted successfully.',
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/accept:`, err);
		return InternalServerErrorResponse('Failed to accept friend request.');
	}
}
