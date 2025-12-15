import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function GET(request: Request) {
	try {
		const session = await requireAuth();
		const { searchParams } = new URL(request.url);
		const limit = parseInt(searchParams.get('limit') || '20');
		const cursor = searchParams.get('cursor');

		// Get pending friend requests where the current user is the RECEIVER
		const friendRequests = await prisma.friendship.findMany({
			where: {
				receiverId: session.userId,
				status: 'PENDING',
				...(cursor ? { createdAt: { lt: new Date(cursor) } } : {}),
			},
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						fullName: true,
						avatar: true,
					},
				},
			},
			orderBy: {
				createdAt: 'desc',
			},
			take: limit + 1, // Fetch one extra to check if there are more
		});

		const hasMore = friendRequests.length > limit;
		const requests = hasMore ? friendRequests.slice(0, limit) : friendRequests;
		const nextCursor = hasMore ? requests[requests.length - 1].createdAt.toISOString() : null;

		return NextResponse.json({ 
			requests: requests.map(req => ({
				id: req.id,
				senderId: req.senderId,
				sender: req.sender,
				createdAt: req.createdAt,
			})),
			hasMore,
			nextCursor,
		});
	} catch (error) {
		console.error('Get friend requests error:', error);
		return NextResponse.json(
			{ error: 'Failed to get friend requests' },
			{ status: 500 }
		);
	}
}
