'use client';

import { useAuth } from '@/lib/auth-context';
import Link from 'next/link';
import { useState } from 'react';

export default function LoginPage() {
	const [email, setEmail] = useState('');
	const [password, setPassword] = useState('');
	const [error, setError] = useState('');
	const [loading, setLoading] = useState(false);
	const { login } = useAuth();

	const handleSubmit = async (e: React.FormEvent) => {
		e.preventDefault();
		setError('');
		setLoading(true);

		try {
			await login(email, password);
		} catch (err) {
			setError(err instanceof Error ? err.message : 'Login failed');
		} finally {
			setLoading(false);
		}
	};

	return (
		<div className="min-h-screen flex items-center justify-center bg-linear-to-br from-indigo-500 via-purple-500 to-pink-500 animate-gradient bg-size-[400%_400%] px-4 sm:px-6">
			<div className="glass p-6 sm:p-8 rounded-3xl shadow-2xl w-full max-w-md animate-slide-up">
				<div className="text-center mb-6 sm:mb-8">
					<h1 className="text-3xl sm:text-4xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600 mb-2">
						VietSign Connect
					</h1>
					<p className="text-sm sm:text-base text-gray-600">
						Sign in to your account
					</p>
				</div>

				<form onSubmit={handleSubmit} className="space-y-4 sm:space-y-6">
					{error && (
						<div className="bg-red-50 border border-red-200 text-red-700 px-4 py-3 rounded-xl text-sm">
							{error}
						</div>
					)}

					<div>
						<label
							htmlFor="email"
							className="block text-md font-medium text-gray-700 mb-2"
						>
							Email
						</label>
						<input
							id="email"
							type="email"
							value={email}
							onChange={(e) => setEmail(e.target.value)}
							required
							className="w-full px-3 sm:px-4 py-2 sm:py-3 bg-white/50 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition outline-none text-sm sm:text-base text-black"
							placeholder="your@email.com"
						/>
					</div>

					<div>
						<label
							htmlFor="password"
							className="block text-md font-medium text-gray-700 mb-2"
						>
							Password
						</label>
						<input
							id="password"
							type="password"
							value={password}
							onChange={(e) => setPassword(e.target.value)}
							required
							className="w-full px-3 sm:px-4 py-2 sm:py-3 bg-white/50 border border-gray-200 rounded-xl focus:ring-2 focus:ring-indigo-500 focus:border-transparent transition outline-none text-sm sm:text-base text-black"
							placeholder="Keep it secret"
						/>
					</div>

					<button
						type="submit"
						disabled={loading}
						className="w-full bg-linear-to-r from-indigo-600 to-purple-600 text-white py-2 sm:py-3 rounded-xl font-bold hover:shadow-lg hover:scale-[1.02] transition disabled:opacity-50 disabled:cursor-not-allowed disabled:hover:scale-100 text-sm sm:text-base"
					>
						{loading ? 'Signing in...' : 'Sign In'}
					</button>
				</form>

				<div className="mt-6 sm:mt-8 text-center">
					<p className="text-base text-gray-600">
						Don&apos;t have an account?{' '}
						<Link
							href="/register"
							className="text-indigo-600 hover:text-indigo-700 font-bold hover:underline"
						>
							Sign up
						</Link>
					</p>
				</div>
			</div>
		</div>
	);
}
