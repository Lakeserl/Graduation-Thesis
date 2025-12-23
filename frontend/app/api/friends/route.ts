import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { FriendshipRepository } from '@/lib/repositories';

export async function GET() {
	try {
		const session = await requireAuth();

		// Get all friends (accepted friendships) with latest messages
		const friendships = await FriendshipRepository.getAcceptedFriends(
			session.user.id
		);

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
			latestMessage?: {
				content: string | null;
				type: string;
				createdAt: Date;
				senderId: string;
			} | null;
		}

		const friends = friendships.map((friendship: FriendshipData) => {
			const friend =
				friendship.senderId === session.user.id
					? friendship.receiver
					: friendship.sender;

			// Calculate if user is online based on lastSeen
			const isOnline =
				new Date().getTime() - new Date(friend.lastSeen).getTime() <
				ONLINE_THRESHOLD;

			return {
				...friend,
				isOnline,
				lastMessage: friendship.latestMessage,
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
