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

		const unsafeBio = user.unsafeMetadata?.bio;
		const bio = typeof unsafeBio === 'string' ? unsafeBio : null;

		await userService.syncUser({
			userId: user.id,
			email: user.primaryEmailAddress?.emailAddress || null,
			firstName: user.firstName,
			lastName: user.lastName,
			avatar: user.hasImage ? user.imageUrl : null,
			bio: bio,
		});

		return Response({
			message: 'User synced successfully',
		});
	} catch (err) {
		return InternalServerErrorResponse((err as Error).message);
	}
}
