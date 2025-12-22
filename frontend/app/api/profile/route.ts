import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { UserRepository } from '@/lib/repositories';

export async function PUT(request: Request) {
	try {
		const session = await requireAuth();
		const { fullName, bio } = await request.json();

		const user = await UserRepository.update(session.user.id, {
			fullName: fullName || undefined,
			bio: bio || undefined,
		});

		return NextResponse.json({ user });
	} catch (error) {
		console.error('Update profile error:', error);
		return NextResponse.json(
			{ message: 'Failed to update profile' },
			{ status: 500 }
		);
	}
}
