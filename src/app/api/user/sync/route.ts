import {
	InternalServerErrorResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';

export async function POST() {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		// User bio
		const unsafeBio = user.unsafeMetadata?.bio;
		const bio = typeof unsafeBio === 'string' ? unsafeBio : null;

		await userService.syncUser({
			userId: user.id,
			email: user.primaryEmailAddress?.emailAddress || null,
			firstName: user.firstName,
			lastName: user.lastName,
			avatar: user.hasImage ? user.imageUrl : null,
			bio,
		});

		return Response({
			message: 'User synced successfully',
		});
	} catch (err) {
		console.error(`Error in POST /api/user/sync:`, err);
		return InternalServerErrorResponse('Failed to sync user.');
	}
}
