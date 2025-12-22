import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';

export async function POST(request: Request) {
	try {
		const session = await requireAuth();
		const { userId } = await request.json();

		if (!userId) {
			return NextResponse.json(
				{ error: 'User ID is required' },
				{ status: 400 }
			);
		}

		if (userId === session.user.id) {
			return NextResponse.json(
				{ error: 'Cannot block yourself' },
				{ status: 400 }
			);
		}

		// Block the user
		const block = await FriendshipRepository.blockUser(session.user.id, userId);

		return NextResponse.json({
			success: true,
			block,
		});
	} catch (error) {
		console.error('Block user error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
