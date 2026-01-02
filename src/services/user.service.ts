import { BaseService } from './base.services';

class UserService extends BaseService {
	async syncUser(userId: string) {
		return this.prisma.user.upsert({
			where: { userId: userId },
			update: {},
			create: { userId: userId },
		});
	}
}

export const userService = new UserService();
