import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { UserRepository, FriendshipRepository } from '@/lib/repositories';

export async function GET(
	request: Request,
	{ params }: { params: Promise<{ userId: string }> }
) {
	try {
		const session = await requireAuth();
		const { userId } = await params;

		const user = await UserRepository.findById(userId);

		if (!user) {
			return NextResponse.json({ error: 'User not found' }, { status: 404 });
		}

		// Check friendship status
		const friendship = await FriendshipRepository.findBetweenUsers(
			session.user.id,
			userId
		);

		return NextResponse.json({
			user,
			friendshipStatus: friendship ? friendship.status : 'NONE',
			friendshipId: friendship?.id,
			isSender: friendship
				? friendship.senderId === session.user.id
				: undefined,
			isReceiver: friendship
				? friendship.receiverId === session.user.id
				: undefined,
		});
	} catch (error) {
		console.error('Get user error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
