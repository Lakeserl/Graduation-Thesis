'use client';

import { useAuth } from '@/lib/auth-context';
import { useRouter, useParams } from 'next/navigation';
import { useEffect } from 'react';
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

	// Send heartbeat every 2 minutes to keep user online
	useHeartbeat();

	useEffect(() => {
		if (!loading && !user) {
			router.push(ROUTES.LOGIN);
		}
	}, [user, loading, router]);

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
					<Link href={PROTECTED_ROUTES.MESSAGES}>
						<h1 className="text-lg sm:text-xl lg:text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600 cursor-pointer">
							VietSign Connect
						</h1>
					</Link>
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
				<div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8 flex-1 min-h-0">
					{/* Sidebar - Hidden on mobile if viewing a conversation? 
                        Actually, for "Messenger" style on mobile, usually you see list OR chat.
                        On desktop (lg), you see both.
                    */}
					<div
						className={`${
							selectedUserId ? 'hidden lg:block' : 'block'
						} lg:col-span-1 min-h-0 overflow-hidden`}
					>
						<ChatSidebar selectedUserId={selectedUserId} />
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
