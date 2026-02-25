import {
	InternalServerErrorResponse,
	NotFoundResponse,
	Response,
	UnauthorizedResponse,
	UserDataMapper,
} from '@/lib/utilities';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';

interface RouteParams {
	userId: string;
}

export async function GET(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId } = await params;

		const theUser = await userService.getUserById(userId);
		if (!theUser) return NotFoundResponse('User');

		const mappedUserData = UserDataMapper(theUser);

		return Response(mappedUserData);
	} catch (err) {
		console.error(`Error in GET /api/users/[userId]:`, err);
		return InternalServerErrorResponse('Failed to fetch user.');
	}
}
