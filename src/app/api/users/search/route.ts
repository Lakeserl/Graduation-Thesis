import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';

export async function GET(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { searchParams } = new URL(request.url);
		const q = searchParams.get('q') ?? '';
		const limit = Math.min(Number(searchParams.get('limit') ?? '20'), 50);

		if (!q.trim()) return Response({ users: [] });

		const searchedUsers = await userService.searchUsersByNameOrEmail(
			q,
			user.id,
			limit
		);

		return Response({
			users: searchedUsers,
		});
	} catch (err) {
		console.error(`Error in GET /api/users/search:`, err);
		return InternalServerErrorResponse('Failed to search users.');
	}
}
