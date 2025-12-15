import { prisma } from '@/lib/db';
import bcrypt from 'bcryptjs';
import { randomBytes } from 'crypto';
import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

export async function POST(request: NextRequest) {
	try {
		const { email, username, password, fullName } = await request.json();

		if (!email || !username || !password || !fullName) {
			return NextResponse.json(
				{
					message: 'Email, username, password, and full name are required',
				},
				{ status: 400 }
			);
		}

		// Check if user exists
		const existingUser = await prisma.user.findFirst({
			where: {
				OR: [{ email }, { username }],
			},
		});

		if (existingUser) {
			return NextResponse.json(
				{ message: 'Email or username already exists' },
				{ status: 400 }
			);
		}

		// Hash password
		const hashedPassword = await bcrypt.hash(password, 10);

		// Create user
		const user = await prisma.user.create({
			data: {
				email,
				username,
				password: hashedPassword,
				fullName: fullName,
			},
		});

		// Create session
		const token = randomBytes(32).toString('hex');
		const expiresAt = new Date();
		expiresAt.setDate(expiresAt.getDate() + 7); // 7 days

		await prisma.session.create({
			data: {
				userId: user.id,
				token,
				expiresAt,
			},
		});

		// Set cookie
		const cookieStore = await cookies();
		cookieStore.set('session-token', token, {
			httpOnly: true,
			secure: process.env.NODE_ENV === 'production',
			sameSite: 'lax',
			expires: expiresAt,
		});

		// Return user without password
		// eslint-disable-next-line @typescript-eslint/no-unused-vars
		const { password: _pwd, ...userWithoutPassword } = user;

		return NextResponse.json({
			user: userWithoutPassword,
			message: 'Registration successful',
		});
	} catch (error) {
		console.error('Registration error:', error);
		return NextResponse.json(
			{ message: 'Internal server error' },
			{ status: 500 }
		);
	}
}
