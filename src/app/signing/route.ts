import { ROUTES } from '@/lib/constants';
import { userService } from '@/services/user.service';
import { currentUser } from '@clerk/nextjs/server';
import { NextResponse } from 'next/server';

export async function GET(request: Request) {
	const user = await currentUser();
	if (!user) return NextResponse.redirect(new URL(ROUTES.LOGIN, request.url));

	await userService.syncUser({
		userId: user.id,
		email: user.primaryEmailAddress?.emailAddress,
		firstName: user.firstName,
		lastName: user.lastName,
		avatar: user.hasImage ? user.imageUrl : null,
	});

	return NextResponse.redirect(new URL(ROUTES.HOME, request.url));
}
