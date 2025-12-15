import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function POST(request: Request) {
	try {
		const session = await requireAuth();
		const { requestId } = await request.json();

		if (!requestId) {
			return NextResponse.json(
				{ error: 'Request ID is required' },
				{ status: 400 }
			);
		}

		// Find the friend request
		const friendRequest = await prisma.friendship.findUnique({
			where: { id: requestId },
		});

		if (!friendRequest) {
			return NextResponse.json(
				{ error: 'Friend request not found' },
				{ status: 404 }
			);
		}

		// Make sure the current user is the receiver
		if (friendRequest.receiverId !== session.userId) {
			return NextResponse.json(
				{ error: 'Unauthorized' },
				{ status: 403 }
			);
		}

		// Delete the friend request
		await prisma.friendship.delete({
			where: { id: requestId },
		});

		return NextResponse.json({ 
			success: true,
			message: 'Friend request rejected'
		});
	} catch (error) {
		console.error('Reject friend request error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
