import { NextRequest, NextResponse } from 'next/server';
import { prisma } from '@/lib/db';
import { cookies } from 'next/headers';

export async function POST(request: NextRequest) {
	try {
		const cookieStore = await cookies();
		const token = cookieStore.get('session-token')?.value;

		if (token) {
			// Delete session and update user status
			const session = await prisma.session.findUnique({
				where: { token },
			});

			if (session) {
				await prisma.user.update({
					where: { id: session.userId },
					data: { lastSeen: new Date() },
				});

				await prisma.session.delete({
					where: { token },
				});
			}
		}

		// Clear cookie
		cookieStore.delete('session-token');

		return NextResponse.json({ message: 'Logout successful' });
	} catch (error) {
		console.error('Logout error:', error);
		return NextResponse.json(
			{ message: 'Internal server error' },
			{ status: 500 }
		);
	}
}
