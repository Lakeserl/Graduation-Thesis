import { ROUTES } from '@/lib/constants';
import { userService } from '@/services/user.service';
import { auth } from '@clerk/nextjs/server';
import { NextResponse } from 'next/server';

export async function GET(request: Request) {
	const { userId } = await auth();
	if (!userId) return NextResponse.redirect(new URL(ROUTES.LOGIN, request.url));

	await userService.syncUser(userId);

	return NextResponse.redirect(new URL(ROUTES.HOME, request.url));
}
