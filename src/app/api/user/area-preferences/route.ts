import {
	InternalServerErrorResponse,
	InvalidResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { userService } from '@/services/user.service';
import { clerkClient, currentUser } from '@clerk/nextjs/server';
import { UserArea } from '../../../../../.prisma/generated';

const VALID_AREAS: UserArea[] = ['Nam', 'Trung', 'Bac'];

export async function POST(request: Request) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const body = await request.json().catch(() => null);
		const area: unknown = body?.area;

		if (!area || !VALID_AREAS.includes(area as UserArea)) {
			return InvalidResponse('area');
		}

		const typedArea = area as UserArea;

		// Persist to DB
		await userService.updateArea(user.id, typedArea);

		// Persist to Clerk publicMetadata
		const client = await clerkClient();
		await client.users.updateUserMetadata(user.id, {
			publicMetadata: {
				...user.publicMetadata,
				area: typedArea,
			},
		});

		return Response({ message: 'Area preference updated successfully' });
	} catch (err) {
		console.error('Error in POST /api/user/area-preferences:', err);
		return InternalServerErrorResponse('Failed to update area preference.');
	}
}
