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

		// Unblock the user (only blocker can unblock)
		await FriendshipRepository.unblockUser(session.user.id, friendshipId);

		return NextResponse.json({
			success: true,
			message: 'User unblocked successfully',
		});
	} catch (error) {
		console.error('Unblock user error:', error);

		if (error instanceof Error) {
			if (error.message === 'Blocked relationship not found') {
				return NextResponse.json(
					{ error: 'Blocked relationship not found' },
					{ status: 404 }
				);
			}
			if (error.message === 'This is not a blocked relationship') {
				return NextResponse.json(
					{ error: 'This is not a blocked relationship' },
					{ status: 400 }
				);
			}
			if (error.message === 'Only the blocker can unblock this user') {
				return NextResponse.json(
					{
						error:
							'You cannot unblock this user. Only the person who blocked can unblock.',
					},
					{ status: 403 }
				);
			}
		}

		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
