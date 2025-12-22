import { requireAuth } from '@/lib/auth';
import { emitLastSeen } from '@/lib/backend-utils';
import { NextResponse } from 'next/server';

export async function POST() {
	try {
		const session = await requireAuth();

		// Update user's lastSeen timestamp
		await emitLastSeen(session.user.id);

		return NextResponse.json({ success: true });
	} catch (error) {
		console.error('Heartbeat error:', error);
		return NextResponse.json(
			{ message: 'Failed to update heartbeat' },
			{ status: 500 }
		);
	}
}
