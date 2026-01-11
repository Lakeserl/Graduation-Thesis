import {
	InternalServerErrorResponse,
	NotFoundResponse,
	Response,
	UserDataMapper,
} from '@/lib/utilities';
import { userService } from '@/services/user.service';

interface RouteParams {
	userId: string;
}

export async function GET(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const { userId } = await params;

		const user = await userService.getUserById(userId);
		if (!user) return NotFoundResponse('User');

		const mappedUserData = UserDataMapper(user);

		return Response(mappedUserData);
	} catch (err) {
		console.error(`Error in GET /api/users/[userId]:`, err);
		return InternalServerErrorResponse('Failed to fetch user.');
	}
}
