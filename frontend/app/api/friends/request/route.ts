import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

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
		const existingFriendship = await prisma.friendship.findFirst({
			where: {
				OR: [
					{ senderId: session.userId, receiverId: receiverId },
					{ senderId: receiverId, receiverId: session.userId },
				],
			},
		});

		if (existingFriendship) {
			return NextResponse.json(
				{ error: 'Friendship already exists or is pending' },
				{ status: 400 }
			);
		}

		const friendship = await prisma.friendship.create({
			data: {
				senderId: session.userId,
				receiverId: receiverId,
				status: 'PENDING',
			},
		});

		return NextResponse.json({ friendship });
	} catch (error) {
		console.error('Friend request error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
