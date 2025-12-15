'use client';

import { useAuth } from '@/lib/auth-context';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';

export default function ProfilePage() {
	const { user, loading, logout, updateUser } = useAuth();
	const router = useRouter();
	const [editing, setEditing] = useState(false);
	const [fullName, setFullName] = useState('');
	const [bio, setBio] = useState('');
	const [saving, setSaving] = useState(false);

	useEffect(() => {
		if (!loading && !user) {
			router.push('/login');
		}
	}, [user, loading, router]);

	useEffect(() => {
		if (user) {
			setFullName(user.fullName || '');
			setBio(user.bio || '');
		}
	}, [user]);

	const handleSave = async () => {
		setSaving(true);
		try {
			const res = await fetch('/api/profile', {
				method: 'PUT',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ fullName, bio }),
			});

			if (res.ok) {
				const data = await res.json();
				updateUser(data.user);
				setEditing(false);
			}
		} catch (error) {
			console.error('Failed to update profile:', error);
		} finally {
			setSaving(false);
		}
	};

	if (loading) {
		return (
			<div className="min-h-screen flex items-center justify-center">
				<div className="text-xl">Loading...</div>
			</div>
		);
	}

	if (!user) {
		return null;
	}

	return (
		<div className="min-h-screen bg-gray-100">
			{/* Header */}
			<header className="bg-white shadow-sm">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 sm:py-4 flex items-center justify-between">
					<Link
						href="/dashboard"
						className="text-xl sm:text-2xl font-bold text-indigo-600"
					>
						VietSign Connect
					</Link>
					<button
						onClick={logout}
						className="px-3 sm:px-4 py-2 text-sm sm:text-base text-red-600 hover:bg-red-50 rounded-lg transition"
					>
						Logout
					</button>
				</div>
			</header>

			{/* Profile Content */}
			<div className="max-w-3xl mx-auto px-4 sm:px-6 py-6 sm:py-8">
				<div className="bg-white rounded-xl shadow-lg p-6 sm:p-8">
					<div className="text-center mb-6 sm:mb-8">
						<div className="w-20 h-20 sm:w-24 sm:h-24 bg-indigo-600 rounded-full flex items-center justify-center text-white text-3xl sm:text-4xl font-bold mx-auto mb-4">
							{user.username[0].toUpperCase()}
						</div>
						<h1 className="text-2xl sm:text-3xl font-bold text-gray-800">
							{user.username}
						</h1>
						<p className="text-sm sm:text-base text-gray-500">{user.email}</p>
					</div>

					<div className="space-y-4 sm:space-y-6">
						<div>
							<label className="block text-sm font-medium text-gray-700 mb-2">
								Full Name
							</label>
							{editing ? (
								<input
									type="text"
									value={fullName}
									onChange={(e) => setFullName(e.target.value)}
									className="w-full px-3 sm:px-4 py-2 sm:py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm sm:text-base text-black"
									placeholder="Your full name"
								/>
							) : (
								<div className="text-base sm:text-lg text-gray-800">
									{user.fullName || 'Not set'}
								</div>
							)}
						</div>

						<div>
							<label className="block text-sm font-medium text-gray-700 mb-2">
								Bio
							</label>
							{editing ? (
								<textarea
									value={bio}
									onChange={(e) => setBio(e.target.value)}
									rows={4}
									className="w-full px-3 sm:px-4 py-2 sm:py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-sm sm:text-base text-black"
									placeholder="Tell us about yourself"
								/>
							) : (
								<div className="text-sm sm:text-base text-gray-800">
									{user.bio || 'No bio yet'}
								</div>
							)}
						</div>

						<div className="flex flex-col sm:flex-row gap-3 sm:gap-4 mt-6 sm:mt-8">
							{editing ? (
								<>
									<button
										onClick={handleSave}
										disabled={saving}
										className="flex-1 bg-indigo-600 text-white py-2 sm:py-3 rounded-lg font-semibold hover:bg-indigo-700 transition disabled:opacity-50 text-sm sm:text-base"
									>
										{saving ? 'Saving...' : 'Save Changes'}
									</button>
									<button
										onClick={() => {
											setEditing(false);
											setFullName(user.fullName || '');
											setBio(user.bio || '');
										}}
										className="flex-1 bg-gray-200 text-gray-700 py-2 sm:py-3 rounded-lg font-semibold hover:bg-gray-300 transition text-sm sm:text-base"
									>
										Cancel
									</button>
								</>
							) : (
								<button
									onClick={() => setEditing(true)}
									className="w-full bg-indigo-600 text-white py-2 sm:py-3 rounded-lg font-semibold hover:bg-indigo-700 transition text-sm sm:text-base"
								>
									Edit Profile
								</button>
							)}
						</div>
					</div>
				</div>
			</div>
		</div>
	);
}
