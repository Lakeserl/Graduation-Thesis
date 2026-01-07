import { BaseService } from './base.services';

class UserService extends BaseService {
	get _() {
		return this.prisma.user;
	}

	async isUserExists(userId: string) {
		const user = await this._.findUnique({
			where: { userId: userId },
			select: { userId: true },
		});

		return !!user;
	}

	async syncUser({
		userId,
		email,
		firstName,
		lastName,
		avatar,
	}: {
		userId: string;
		email?: string | null;
		firstName?: string | null;
		lastName?: string | null;
		avatar?: string | null;
	}) {
		email ??= '';
		firstName ??= '';
		lastName ??= '';

		return this._.upsert({
			where: { userId: userId },
			update: {
				firstName: firstName,
				lastName: lastName,
				email: email,
				avatar: avatar,
			},
			create: {
				userId: userId,
				firstName: firstName,
				lastName: lastName,
				email: email,
				avatar: avatar,
			},
		});
	}

	async updateLastSeen(userId: string) {
		return this._.update({
			where: { userId: userId },
			data: { lastSeen: new Date() },
		});
	}
}

export const userService = new UserService();
