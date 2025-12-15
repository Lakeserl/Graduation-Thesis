import { emitLastSeen } from '@/lib/backend-utils';
import { UserRepository } from '@/lib/repositories';
import { prisma } from '@/lib/db';
import bcrypt from 'bcryptjs';
import { randomBytes } from 'crypto';
import { cookies } from 'next/headers';
import { NextRequest, NextResponse } from 'next/server';

export async function POST(request: NextRequest) {
	try {
		const { email, password } = await request.json();

		if (!email || !password) {
			return NextResponse.json(
				{ message: 'Email and password are required' },
				{ status: 400 }
			);
		}

		// Find user
		const user = await UserRepository.findByEmail(email);

		if (!user) {
			return NextResponse.json(
				{ message: 'Invalid credentials' },
				{ status: 401 }
			);
		}

		// Verify password
		const isValid = await bcrypt.compare(password, user.password);
		if (!isValid) {
			return NextResponse.json(
				{ message: 'Invalid credentials' },
				{ status: 401 }
			);
		}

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

		// Update user last seen timestamp
		await emitLastSeen(user.id);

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
			message: 'Login successful',
		});
	} catch (error) {
		console.error('Login error:', error);
		return NextResponse.json(
			{ message: 'Internal server error' },
			{ status: 500 }
		);
	}
}
