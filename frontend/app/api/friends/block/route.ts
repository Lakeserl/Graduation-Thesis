import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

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

		if (userId === session.userId) {
			return NextResponse.json(
				{ error: 'Cannot block yourself' },
				{ status: 400 }
			);
		}

		// Delete any existing friendship or pending requests between users
		await prisma.friendship.deleteMany({
			where: {
				OR: [
					{ senderId: session.userId, receiverId: userId },
					{ senderId: userId, receiverId: session.userId },
				],
			},
		});

		// Create a blocked relationship
		const block = await prisma.friendship.create({
			data: {
				senderId: session.userId,
				receiverId: userId,
				status: 'BLOCKED',
			},
		});

		return NextResponse.json({
			success: true,
			block
		});
	} catch (error) {
		console.error('Block user error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
