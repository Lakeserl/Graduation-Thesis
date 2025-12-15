import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function GET(
	request: Request,
	{ params }: { params: Promise<{ userId: string }> }
) {
	try {
		const session = await requireAuth();
		const { userId } = await params;

		const user = await prisma.user.findUnique({
			where: { id: userId },
			select: {
				id: true,
				username: true,
				fullName: true,
				avatar: true,
				lastSeen: true,
			},
		});

		if (!user) {
			return NextResponse.json({ error: 'User not found' }, { status: 404 });
		}

		// Check friendship status
		const friendship = await prisma.friendship.findFirst({
			where: {
				OR: [
					{ senderId: session.userId, receiverId: userId },
					{ senderId: userId, receiverId: session.userId },
				],
			},
		});

		return NextResponse.json({
			user,
			friendshipStatus: friendship ? friendship.status : 'NONE',
			friendshipId: friendship?.id,
			isSender: friendship ? friendship.senderId === session.userId : undefined,
			isReceiver: friendship ? friendship.receiverId === session.userId : undefined,
		});
	} catch (error) {
		console.error('Get user error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
