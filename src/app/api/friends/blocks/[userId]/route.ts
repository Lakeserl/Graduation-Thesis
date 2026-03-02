import {
	ErrorResponse,
	InternalServerErrorResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { currentUser } from '@clerk/nextjs/server';
import { FriendshipStatus } from '../../../../../../.prisma/generated';

interface RouteParams {
	userId: string;
}

export async function DELETE(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId } = await params;
		if (userId === user.id) return SelfActionNotAllowedResponse();

		const straightlyStatus =
			await friendshipService.getFriendshipStatusStraightly(user.id, userId);
		if (straightlyStatus?.status !== FriendshipStatus.BLOCKED)
			return ErrorResponse(new Error('You have not blocked this user.'));

		await friendshipService.doUnblockUser(user.id, userId);

		return Response({
			message: 'User unblocked successfully.',
		});
	} catch (err) {
		console.error(`Error in DELETE /api/friends/blocks/[userId]:`, err);
		return InternalServerErrorResponse('Failed to unblock user.');
	}
}
