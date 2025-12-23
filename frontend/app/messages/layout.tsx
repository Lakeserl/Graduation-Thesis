'use client';

import { useAuth } from '@/lib/auth-context';
import { useRouter, useParams } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useHeartbeat } from '@/hooks/useHeartbeat';
import ChatSidebar from '@/components/ChatSidebar';
import { PROTECTED_ROUTES, ROUTES } from '@/lib/constants/routes';

export default function MessagesLayout({
	children,
}: {
	children: React.ReactNode;
}) {
	const { user, loading, logout } = useAuth();
	const router = useRouter();
	const params = useParams();
	const selectedUserId = params.userId as string | undefined;
	const [showSidebar, setShowSidebar] = useState(false);

	// Send heartbeat every 2 minutes to keep user online
	useHeartbeat();

	useEffect(() => {
		if (!loading && !user) {
			router.push(ROUTES.LOGIN);
		}
	}, [user, loading, router]);

	// Close sidebar when selecting a user on mobile
	useEffect(() => {
		const timer = setTimeout(() => {
			if (selectedUserId) {
				setShowSidebar(false);
			}
		}, 0);
		return () => clearTimeout(timer);
	}, [selectedUserId]);

	if (loading) {
		return (
			<div className="min-h-screen flex items-center justify-center bg-linear-to-br from-indigo-500 via-purple-500 to-pink-500">
				<div className="animate-spin rounded-full h-16 w-16 border-t-4 border-b-4 border-white"></div>
			</div>
		);
	}

	if (!user) {
		return null;
	}

	return (
		<div className="h-screen bg-linear-to-br from-indigo-100 via-purple-50 to-pink-100 flex flex-col overflow-hidden">
			{/* Header */}
			<header className="glass z-50 shadow-sm shrink-0">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 sm:py-4 flex items-center justify-between">
					<div className="flex items-center gap-3">
						{/* Toggle Sidebar Button (Mobile Only) */}
						{selectedUserId && (
							<button
								onClick={() => setShowSidebar(!showSidebar)}
								className="lg:hidden p-2 rounded-full hover:bg-white/50 transition"
								aria-label="Toggle conversations"
							>
								<svg
									xmlns="http://www.w3.org/2000/svg"
									className="h-6 w-6 text-indigo-600"
									fill="none"
									viewBox="0 0 24 24"
									stroke="currentColor"
								>
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d="M4 6h16M4 12h16M4 18h16"
									/>
								</svg>
							</button>
						)}
						<Link href={PROTECTED_ROUTES.MESSAGES}>
							<h1 className="text-lg sm:text-xl lg:text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600 cursor-pointer">
								VietSign Connect
							</h1>
						</Link>
					</div>
					<div className="flex items-center gap-2 sm:gap-4">
						<Link
							href={PROTECTED_ROUTES.PROFILE}
							className="flex items-center gap-2 sm:gap-3 hover:bg-white/50 px-2 sm:px-4 py-2 rounded-full transition group"
						>
							<div className="w-8 h-8 sm:w-10 sm:h-10 bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-md group-hover:scale-110 transition text-sm sm:text-base">
								{user.username[0].toUpperCase()}
							</div>
							<span className="hidden sm:inline font-medium text-gray-700 group-hover:text-indigo-600 transition">
								{user.username}
							</span>
						</Link>
						<button
							onClick={logout}
							className="px-3 sm:px-4 py-2 text-sm sm:text-base text-red-600 hover:bg-red-50 rounded-full transition font-medium"
						>
							Logout
						</button>
					</div>
				</div>
			</header>

			{/* Main Content */}
			<div className="flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 py-4 sm:py-8 flex flex-col min-h-0">
				<div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8 flex-1 min-h-0 relative">
					{/* Sidebar - Overlay on mobile when toggled, static on desktop */}
					<div
						className={`${
							selectedUserId && !showSidebar ? 'hidden' : 'block'
						} lg:block lg:col-span-1 min-h-0 overflow-hidden ${
							selectedUserId
								? 'absolute inset-0 z-50 lg:static lg:z-auto bg-white'
								: 'relative'
						}`}
					>
						<div className="h-full relative bg-white">
							{/* Close button for mobile overlay */}
							{selectedUserId && showSidebar && (
								<button
									onClick={() => setShowSidebar(false)}
									className="absolute -top-12 right-4 z-10 p-2 bg-red-500 text-white rounded-full shadow-lg lg:hidden hover:bg-red-600 transition"
									aria-label="Close sidebar"
								>
									<svg
										xmlns="http://www.w3.org/2000/svg"
										className="h-5 w-5"
										fill="none"
										viewBox="0 0 24 24"
										stroke="currentColor"
									>
										<path
											strokeLinecap="round"
											strokeLinejoin="round"
											strokeWidth={2}
											d="M6 18L18 6M6 6l12 12"
										/>
									</svg>
								</button>
							)}
							<ChatSidebar
								selectedUserId={selectedUserId}
								onFriendClick={() => setShowSidebar(false)}
							/>
						</div>
					</div>

					{/* Chat Area */}
					<div
						className={`${
							!selectedUserId ? 'hidden lg:flex' : 'flex'
						} lg:col-span-2 min-h-0 flex-col`}
					>
						{children}
					</div>
				</div>
			</div>
		</div>
	);
}
