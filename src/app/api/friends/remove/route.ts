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

		if (friendshipStatus.status !== FriendshipStatus.ACCEPTED)
			return ErrorResponse(new Error('You are not friends with this user.'));

		await friendshipService.doRejectFriendRequestById(friendshipStatus.id);

		return Response({
			message: 'Friend removed successfully.',
		});
	} catch (err) {
		console.error(`Error in POST /api/friends/remove:`, err);
		return InternalServerErrorResponse('Failed to remove friend.');
	}
}
