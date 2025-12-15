import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';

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
		if (friendRequest.receiverId !== session.userId) {
			return NextResponse.json({ error: 'Unauthorized' }, { status: 403 });
		}

		// Update the friendship status to ACCEPTED
		const updatedFriendship = await FriendshipRepository.acceptFriendRequest(
			requestId
		);

		return NextResponse.json({
			success: true,
			friendship: updatedFriendship,
		});
	} catch (error) {
		console.error('Accept friend request error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
