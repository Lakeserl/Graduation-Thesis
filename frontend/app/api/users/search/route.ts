import { NextResponse } from 'next/server';
import { requireAuth } from '@/lib/auth';
import { UserRepository } from '@/lib/repositories';

export async function GET(request: Request) {
	try {
		const session = await requireAuth();
		const { searchParams } = new URL(request.url);
		const query = searchParams.get('q');
		const page = parseInt(searchParams.get('page') || '1');

		if (!query) {
			return NextResponse.json({ users: [], hasMore: false });
		}

		// Use UserRepository.searchByUsername (it already excludes current user)
		// Note: This uses limit of 10 internally, pagination not yet implemented in repo
		const users = await UserRepository.searchByUsername(query, session.user.id);

		return NextResponse.json({
			users,
			hasMore: false, // UserRepository.searchByUsername has fixed limit of 10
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
