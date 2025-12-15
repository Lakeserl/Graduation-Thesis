import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function PUT(request: Request) {
	try {
		const session = await requireAuth();
		const { fullName, bio } = await request.json();

		const user = await prisma.user.update({
			where: { id: session.userId },
			data: {
				fullName: fullName || null,
				bio: bio || null,
			},
		});

		// eslint-disable-next-line @typescript-eslint/no-unused-vars
		const { password: _pwd, ...userWithoutPassword } = user;

		return NextResponse.json({ user: userWithoutPassword });
	} catch (error) {
		console.error('Update profile error:', error);
		return NextResponse.json(
			{ message: 'Failed to update profile' },
			{ status: 500 }
		);
	}
}
