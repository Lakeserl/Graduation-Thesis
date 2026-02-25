import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
	UserDataMapper,
} from '@/lib/utilities';
import { friendshipService } from '@/services/friendship.service';
import { currentUser } from '@clerk/nextjs/server';

export async function GET() {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const friends = await friendshipService.getAcceptedFriends(user.id);

		const mappedFriends = friends.map((friend) => {
			// Determine the opposite user in the friendship, not self.
			const oppositeUser =
				friend.senderId === user.id ? friend.receiver : friend.sender;

			return UserDataMapper(oppositeUser);
		});

		return Response({
			friends: mappedFriends,
		});
	} catch (err) {
		console.error(`Error in GET /api/friends/:`, err);
		return InternalServerErrorResponse('Failed to fetch friends.');
	}
}
