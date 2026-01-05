import { BaseService } from './base.services';

class UserService extends BaseService {
	async syncUser({
		userId,
		email,
		firstName,
		lastName,
	}: {
		userId: string;
		email?: string | null;
		firstName?: string | null;
		lastName?: string | null;
	}) {
		email ??= '';
		firstName ??= '';
		lastName ??= '';

		return this.prisma.user.upsert({
			where: { userId: userId },
			update: { firstName: firstName, lastName: lastName, email: email },
			create: {
				userId: userId,
				firstName: firstName,
				lastName: lastName,
				email: email,
			},
		});
	}

	async updateLastSeen(userId: string) {
		return this.prisma.user.update({
			where: { userId: userId },
			data: { lastSeen: new Date() },
		});
	}
}

export const userService = new UserService();
