import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';

export async function POST(request: Request) {
	try {
		const session = await requireAuth();
		const { receiverId } = await request.json();

		if (!receiverId) {
			return NextResponse.json(
				{ error: 'Receiver ID is required' },
				{ status: 400 }
			);
		}

		if (receiverId === session.userId) {
			return NextResponse.json(
				{ error: 'Cannot send friend request to yourself' },
				{ status: 400 }
			);
		}

		// Check if friendship already exists
		const existingFriendship = await FriendshipRepository.findBetweenUsers(
			session.userId,
			receiverId
		);

		if (existingFriendship) {
			return NextResponse.json(
				{ error: 'Friendship already exists or is pending' },
				{ status: 400 }
			);
		}

		const friendship = await FriendshipRepository.createFriendRequest(
			session.userId,
			receiverId
		);

		return NextResponse.json({ friendship });
	} catch (error) {
		console.error('Friend request error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
