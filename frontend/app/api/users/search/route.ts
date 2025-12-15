import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { prisma } from '@/lib/db';

export async function GET(request: Request) {
	try {
		const session = await requireAuth();
		const { searchParams } = new URL(request.url);
		const query = searchParams.get('q');
		const page = parseInt(searchParams.get('page') || '1');
		const limit = parseInt(searchParams.get('limit') || '10');
		const skip = (page - 1) * limit;

		if (!query) {
			return NextResponse.json({ users: [], hasMore: false });
		}

		const users = await prisma.user.findMany({
			where: {
				AND: [
					{
						id: { not: session.userId },
					},
					{
						OR: [
							{ username: { contains: query, mode: 'insensitive' } },
							{ email: { contains: query, mode: 'insensitive' } },
							{ fullName: { contains: query, mode: 'insensitive' } },
						],
					},
				],
			},
			select: {
				id: true,
				username: true,
				fullName: true,
				avatar: true,
			},
			skip,
			take: limit + 1, // Fetch one more to check if there are more results
		});

		const hasMore = users.length > limit;
		const results = hasMore ? users.slice(0, limit) : users;

		return NextResponse.json({
			users: results,
			hasMore,
			page,
		});
	} catch (error) {
		console.error('Search error:', error);
		return NextResponse.json(
			{ error: 'Internal server error' },
			{ status: 500 }
		);
	}
}
