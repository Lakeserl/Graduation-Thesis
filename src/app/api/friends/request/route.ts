import {
	BadRequestResponse,
	ErrorResponse,
	InternalServerErrorResponse,
	NotFoundResponse,
	RequiredResponse,
	Response,
	SelfActionNotAllowedResponse,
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
		const { receiverId } = reqPayload;

		if (!receiverId) return RequiredResponse('receiverId');
		if (receiverId === user.id) return SelfActionNotAllowedResponse();

		const friendshipStatus = await friendshipService.getFriendshipStatus(
			user.id,
			receiverId
		);
		if (!friendshipStatus) return NotFoundResponse('This user ID');

		if (friendshipStatus.status === FriendshipStatus.ACCEPTED)
			return ErrorResponse(
				new Error('You are already friends with this user.')
			);
		if (friendshipStatus.status === FriendshipStatus.PENDING)
			return ErrorResponse(
				new Error('A friend request is already pending between these users.')
			);
		if (friendshipStatus.status === FriendshipStatus.BLOCKED)
			return ErrorResponse(
				new Error('You are blocked by this user or have blocked this user.')
			);

		const created = await friendshipService.createFriendRequest(
			user.id,
			receiverId
		);

		return Response({
			message: 'Friend request sent successfully.',
			requestId: created.id,
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/request:`, err);
		return InternalServerErrorResponse('Failed to send friend request.');
	}
}
