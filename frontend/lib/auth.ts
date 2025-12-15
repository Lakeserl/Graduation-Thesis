import { cookies } from 'next/headers';
import { prisma } from './db';

export async function getSession() {
	const cookieStore = await cookies();
	const token = cookieStore.get('session-token')?.value;

	if (!token) {
		return null;
	}

	const session = await prisma.session.findUnique({
		where: { token },
		include: { user: true },
	});

	if (!session || session.expiresAt < new Date()) {
		return null;
	}

	return session;
}

export async function requireAuth() {
	const session = await getSession();
	if (!session) {
		throw new Error('Unauthorized');
	}
	return session;
}
