import { NextRequest, NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { MessageRepository } from '@/lib/repositories';
import { prisma } from '@/lib/db';

export async function GET(
	request: NextRequest,
	{ params }: { params: Promise<{ userId: string }> }
) {
	try {
		const session = await requireAuth();
		const { userId: friendId } = await params;

		// Get pagination parameters from query string
		const { searchParams } = new URL(request.url);
		const cursor = searchParams.get('cursor'); // Message ID to start from
		const limit = parseInt(searchParams.get('limit') || '50', 10);

		// Build query conditions
		const whereCondition = {
			OR: [
				{ senderId: session.user.id, receiverId: friendId },
				{ senderId: friendId, receiverId: session.user.id },
			],
		};

		// Get messages with cursor-based pagination
		const messages = await prisma.message.findMany({
			where: cursor
				? {
						AND: [
							whereCondition,
							{
								createdAt: {
									lt: (
										await prisma.message.findUnique({
											where: { id: cursor },
											select: { createdAt: true },
										})
									)?.createdAt,
								},
							},
						],
					}
				: whereCondition,
			include: {
				sender: {
					select: {
						id: true,
						username: true,
						avatar: true,
					},
				},
			},
			orderBy: { createdAt: 'desc' },
			take: limit,
		});

		// Reverse to show oldest first
		const reversedMessages = messages.reverse();

		// Check if there are more messages
		const hasMore = messages.length === limit;

		return NextResponse.json({
			messages: reversedMessages,
			hasMore,
			nextCursor: messages.length > 0 ? messages[0].id : null,
		});
	} catch (error) {
		console.error('Get messages error:', error);
		return NextResponse.json(
			{ message: 'Failed to get messages' },
			{ status: 500 }
		);
	}
}

export async function POST(
	request: NextRequest,
	{ params }: { params: Promise<{ userId: string }> }
) {
	try {
		const session = await requireAuth();
		const { content, type = 'TEXT' } = await request.json();
		const { userId: receiverId } = await params;

		const message = await MessageRepository.create({
			content,
			type: type as 'TEXT' | 'VIDEO' | 'SIGN_LANGUAGE',
			senderId: session.user.id,
			receiverId,
		});

		// Emit new message via Socket.IO
		// eslint-disable-next-line @typescript-eslint/no-explicit-any
		const io = (global as any).io;
		if (io) {
			const roomId = [session.user.id, receiverId].sort().join('-');
			io.to(roomId).emit('new-message', {
				message: {
					...message,
					sender: {
						id: session.user.id,
						username: session.user.username,
						avatar: session.user.avatar,
					},
				},
			});
		}

		return NextResponse.json({ message });
	} catch (error) {
		console.error('Send message error:', error);
		return NextResponse.json(
			{ message: 'Failed to send message' },
			{ status: 500 }
		);
	}
}
