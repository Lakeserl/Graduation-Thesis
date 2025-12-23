import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';

export async function GET(request: Request) {
	try {
		const session = await requireAuth();
		const { searchParams } = new URL(request.url);
		const limit = parseInt(searchParams.get('limit') || '20');
		const cursor = searchParams.get('cursor');

		// Get pending friend requests where the current user is the RECEIVER
		const result = await FriendshipRepository.getPendingRequests(
			session.user.id,
			{
				limit,
				...(cursor && { cursor: new Date(cursor) }),
			}
		);

		return NextResponse.json({
			requests: result.requests.map((req) => ({
				id: req.id,
				senderId: req.senderId,
				sender: req.sender,
				createdAt: req.createdAt,
			})),
			hasMore: result.hasMore,
			nextCursor: result.nextCursor?.toISOString() || null,
		});
	} catch (error) {
		console.error('Get friend requests error:', error);
		return NextResponse.json(
			{ error: 'Failed to get friend requests' },
			{ status: 500 }
		);
	}
}
