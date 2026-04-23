import { ROUTES } from '@/lib/constants';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';
import { NextResponse } from 'next/server';
import { UserArea } from '../../../.prisma/generated';

export async function GET(request: Request) {
	const user = await currentUser();
	if (!user) return NextResponse.redirect(new URL(ROUTES.LOGIN, request.url));

	// User bio
	const unsafeBio = user.unsafeMetadata?.bio;
	const bio = typeof unsafeBio === 'string' ? unsafeBio : null;

	const area = (user.publicMetadata?.area as UserArea) ?? undefined;

	await userService.syncUser({
		userId: user.id,
		email: user.primaryEmailAddress?.emailAddress,
		firstName: user.firstName,
		lastName: user.lastName,
		avatar: user.hasImage ? user.imageUrl : null,
		bio,
		area,
	});

	return NextResponse.redirect(new URL(ROUTES.HOME, request.url));
}
