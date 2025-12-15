import { prisma } from '../db';
import { Prisma } from '@prisma/client';

/**
 * User Repository
 * Handles all database operations related to users
 */
export class UserRepository {
	/**
	 * Find a user by ID
	 */
	static async findById(id: string) {
		return await prisma.user.findUnique({
			where: { id },
			select: {
				id: true,
				username: true,
				email: true,
				fullName: true,
				avatar: true,
				bio: true,
				createdAt: true,
				updatedAt: true,
			},
		});
	}

	/**
	 * Find a user by email
	 */
	static async findByEmail(email: string) {
		return await prisma.user.findUnique({
			where: { email },
		});
	}

	/**
	 * Find a user by username
	 */
	static async findByUsername(username: string) {
		return await prisma.user.findUnique({
			where: { username },
		});
	}

	/**
	 * Find a user by email or username
	 */
	static async findByEmailOrUsername(identifier: string) {
		return await prisma.user.findFirst({
			where: {
				OR: [{ email: identifier }, { username: identifier }],
			},
		});
	}

	/**
	 * Search users by username (case-insensitive)
	 */
	static async searchByUsername(query: string, excludeUserId?: string) {
		return await prisma.user.findMany({
			where: {
				username: {
					contains: query,
					mode: 'insensitive',
				},
				...(excludeUserId && { id: { not: excludeUserId } }),
			},
			select: {
				id: true,
				username: true,
				email: true,
				fullName: true,
				avatar: true,
			},
			take: 10,
		});
	}

	/**
	 * Create a new user
	 */
	static async create(data: Prisma.UserCreateInput) {
		return await prisma.user.create({
			data,
			select: {
				id: true,
				username: true,
				email: true,
				fullName: true,
				avatar: true,
				createdAt: true,
			},
		});
	}

	/**
	 * Update user profile
	 */
	static async update(id: string, data: Prisma.UserUpdateInput) {
		return await prisma.user.update({
			where: { id },
			data,
			select: {
				id: true,
				username: true,
				email: true,
				fullName: true,
				avatar: true,
				bio: true,
				updatedAt: true,
			},
		});
	}

	/**
	 * Update user's last seen timestamp
	 */
	static async updateLastSeen(id: string) {
		return await prisma.user.update({
			where: { id },
			data: {
				lastSeen: new Date(),
			},
		});
	}

	/**
	 * Delete a user
	 */
	static async delete(id: string) {
		return await prisma.user.delete({
			where: { id },
		});
	}
}
