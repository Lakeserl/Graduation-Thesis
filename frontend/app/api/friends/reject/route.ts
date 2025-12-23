import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';
import { NextResponse } from 'next/server';

export async function POST(request: Request) {
	try {
		const session = await requireAuth();
		const { requestId } = await request.json();

		if (!requestId) {
			return NextResponse.json(
				{ error: 'Request ID is required' },
				{ status: 400 }
			);
		}

		// Find the friend request
		const friendRequest = await FriendshipRepository.findById(requestId);

		if (!friendRequest) {
			return NextResponse.json(
				{ error: 'Friend request not found' },
				{ status: 404 }
			);
		}

		// Make sure the current user is the receiver
		// or sender of the friend request
		if (
			friendRequest.receiverId !== session.user.id &&
			friendRequest.senderId !== session.user.id
		) {
			return NextResponse.json({ error: 'Unauthorized' }, { status: 403 });
		}

		// Delete the friend request
		await FriendshipRepository.rejectFriendRequest(requestId);

		return NextResponse.json({
			success: true,
			message: 'Friend request rejected',
		});
	} catch (error) {
		console.error('Reject friend request error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
