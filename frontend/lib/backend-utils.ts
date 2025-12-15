import { prisma } from './db';

export async function emitLastSeen(userId: string) {
	await prisma.user.update({
		where: { id: userId },
		data: { lastSeen: new Date() },
	});
}
