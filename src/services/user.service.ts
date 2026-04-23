import { UserArea } from '../../.prisma/generated';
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
		area,
	}: {
		userId: string;
		email?: string | null;
		firstName?: string | null;
		lastName?: string | null;
		avatar?: string | null;
		bio?: string | null;
		area?: UserArea;
	}) {
		email ??= '';
		firstName ??= '';
		lastName ??= '';

		const payloadObj: { [key: string]: string | null } = {
			userId,
			firstName,
			lastName,
			email,
		};
		if (avatar) payloadObj.avatar = avatar;
		if (bio) payloadObj.bio = bio;
		if (area) payloadObj.area = area;

		return this._.upsert({
			where: { userId: userId },
			update: payloadObj,
			/* eslint-disable @typescript-eslint/no-explicit-any */
			create: payloadObj as any,
		});
	}

	updateLastSeen(userId: string) {
		return this._.update({
			where: { userId: userId },
			data: { lastSeen: new Date() },
		});
	}

	updateArea(userId: string, area: UserArea) {
		return this._.update({
			where: { userId: userId },
			data: { area },
		});
	}

	searchUsersByNameOrEmail(
		query: string,
		excludeUserId: string,
		limit: number = 20
	) {
		return this._.findMany({
			where: {
				NOT: { userId: excludeUserId },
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
