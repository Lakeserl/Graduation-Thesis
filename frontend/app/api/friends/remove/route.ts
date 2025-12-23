import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';
import { NextResponse } from 'next/server';

export async function POST(request: Request) {
	try {
		const session = await requireAuth();
		const { friendshipId } = await request.json();

		if (!friendshipId) {
			return NextResponse.json(
				{ error: 'Friendship ID is required' },
				{ status: 400 }
			);
		}

		// Remove the friend (with authorization check inside)
		await FriendshipRepository.removeFriend(session.user.id, friendshipId);

		return NextResponse.json({
			success: true,
			message: 'Friend removed successfully',
		});
	} catch (error) {
		console.error('Remove friend error:', error);

		if (error instanceof Error) {
			if (error.message === 'Friendship not found') {
				return NextResponse.json(
					{ error: 'Friendship not found' },
					{ status: 404 }
				);
			}
			if (error.message === 'This is not an accepted friendship') {
				return NextResponse.json(
					{ error: 'This is not an accepted friendship' },
					{ status: 400 }
				);
			}
			if (error.message === 'You are not part of this friendship') {
				return NextResponse.json({ error: 'Unauthorized' }, { status: 403 });
			}
		}

		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
