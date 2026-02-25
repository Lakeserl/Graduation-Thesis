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

	getUserById(userId: string) {
		return this._.findUnique({
			where: { userId: userId },
			select: {
				userId: true,
				firstName: true,
				lastName: true,
				avatar: true,
				bio: true,
			},
		});
	}

	syncUser({
		userId,
		email,
		firstName,
		lastName,
		avatar,
		bio,
	}: {
		userId: string;
		email?: string | null;
		firstName?: string | null;
		lastName?: string | null;
		avatar?: string | null;
		bio?: string | null;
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
				bio: bio,
			},
			create: {
				userId: userId,
				firstName: firstName,
				lastName: lastName,
				email: email,
				avatar: avatar,
				bio: bio,
			},
		});
	}

	updateLastSeen(userId: string) {
		return this._.update({
			where: { userId: userId },
			data: { lastSeen: new Date() },
		});
	}

	searchUsersByNameOrEmail(query: string, limit: number = 20) {
		return this._.findMany({
			where: {
				OR: [
					{
						firstName: {
							contains: query,
							mode: 'insensitive',
						},
					},
					{
						lastName: {
							contains: query,
							mode: 'insensitive',
						},
					},
					{
						email: {
							contains: query,
							mode: 'insensitive',
						},
					},
				],
			},
			select: {
				userId: true,
				firstName: true,
				lastName: true,
				email: true,
				avatar: true,
				bio: true,
			},
			take: limit,
		});
	}
}

export const userService = new UserService();
