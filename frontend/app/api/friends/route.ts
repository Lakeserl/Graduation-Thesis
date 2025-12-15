import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function GET() {
	try {
		const session = await requireAuth();

		// Get all friends (accepted friendships)
		const friendships = await prisma.friendship.findMany({
			where: {
				OR: [
					{ senderId: session.userId, status: 'ACCEPTED' },
					{ receiverId: session.userId, status: 'ACCEPTED' },
				],
			},
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						fullName: true,
						avatar: true,
						lastSeen: true,
					},
				},
				receiver: {
					select: {
						id: true,
						username: true,
						fullName: true,
						avatar: true,
						lastSeen: true,
					},
				},
			},
		});

		// Extract friend data and calculate isOnline based on lastSeen
		// User is online if lastSeen is within 5 minutes
		const ONLINE_THRESHOLD = 5 * 60 * 1000; // 5 minutes in milliseconds

		interface FriendshipData {
			senderId: string;
			receiverId: string;
			sender: {
				id: string;
				username: string;
				fullName: string | null;
				avatar: string | null;
				lastSeen: Date;
			};
			receiver: {
				id: string;
				username: string;
				fullName: string | null;
				avatar: string | null;
				lastSeen: Date;
			};
		}

		const friends = friendships.map((friendship: FriendshipData) => {
			const friend =
				friendship.senderId === session.userId
					? friendship.receiver
					: friendship.sender;

			// Calculate if user is online based on lastSeen
			const isOnline =
				new Date().getTime() - new Date(friend.lastSeen).getTime() <
				ONLINE_THRESHOLD;

			return {
				...friend,
				isOnline,
			};
		});

		return NextResponse.json({ friends });
	} catch (error) {
		console.error('Get friends error:', error);
		return NextResponse.json(
			{ message: 'Failed to get friends' },
			{ status: 500 }
		);
	}
}
