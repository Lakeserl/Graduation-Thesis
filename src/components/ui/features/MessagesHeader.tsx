'use client';

import { SocketProvider } from '@/components/context/SocketContext';
import { useConversations } from '@/hooks/useConversations';
import { useFriends } from '@/hooks/useFriends';
import { PROTECTED_ROUTES, ROUTES } from '@/lib/constants';
import { conversationsActions } from '@/redux/conversations/ConversationsSlice';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch } from '@/redux/hooks';
import { messagesActions } from '@/redux/messages/MessagesSlice';
import { usersActions } from '@/redux/users/UsersSlice';
import { disconnectSocket } from '@/lib/utilities/socketClient';
import { useAuth, useUser } from '@clerk/nextjs';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { AvatarFrame } from '../display/AvatarFrame';
import { GatewayListener } from './GatewayListener';

export function MessagesHeader() {
	const { user } = useUser();
	const auth = useAuth();

	// Dispose/Clean up on logout
	const dispatch = useAppDispatch();
	const { ConversationDispose } = conversationsActions;
	const { MessagesDispose } = messagesActions;
	const { UsersDispose } = usersActions;
	const { FriendsDispose } = friendsActions;

	// For user dropdown menu
	const [showUserMenu, setShowUserMenu] = useState(false);
	const menuRef = useRef<HTMLDivElement>(null);

	// Close dropdown when clicking outside
	useEffect(() => {
		function handleClickOutside(event: MouseEvent) {
			if (menuRef.current && !menuRef.current.contains(event.target as Node)) {
				setShowUserMenu(false);
			}
		}

		if (showUserMenu) {
			document.addEventListener('mousedown', handleClickOutside);
		}

		return () => {
			document.removeEventListener('mousedown', handleClickOutside);
		};
	}, [showUserMenu]);

	const handleLogout = async () => {
		console.log('Logging out...');

		disconnectSocket();

		await auth.signOut({ redirectUrl: ROUTES.LOGIN }).then(() => {
			dispatch(ConversationDispose());
			dispatch(MessagesDispose());
			dispatch(UsersDispose());
			dispatch(FriendsDispose());
		});
	};

	// Fetch conversations
	useConversations(user?.id || '');
	// Fetch friend requests (to show pending status in conversations)
	useFriends(user?.id || '');

	return (
		<SocketProvider>
			<GatewayListener />
			<header className="glass z-40 shadow-sm shrink-0">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 sm:py-4 flex items-center justify-between">
					<div className="flex items-center gap-3">
						<Link href={PROTECTED_ROUTES.MESSAGES}>
							<h1 className="text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600 cursor-pointer">
								Sign Connect
							</h1>
						</Link>
					</div>
					{/* User Profile Dropdown */}
					<div className="relative" ref={menuRef}>
						<button
							onClick={() => setShowUserMenu(!showUserMenu)}
							className="flex items-center gap-2 sm:gap-3 hover:bg-white/50 px-2 sm:px-4 py-2 rounded-full transition group"
						>
							<AvatarFrame
								avatarUrl={user?.imageUrl}
								username={user?.firstName}
								frameWidth={10}
							/>
							<span className="hidden sm:inline font-medium text-gray-700 group-hover:text-indigo-600 transition">
								{user?.firstName || 'User'}
							</span>
							{/* Chevron icon */}
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className={`hidden sm:block h-4 w-4 text-gray-500 transition-transform ${showUserMenu ? 'rotate-180' : ''}`}
								fill="none"
								viewBox="0 0 24 24"
								stroke="currentColor"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M19 9l-7 7-7-7"
								/>
							</svg>
						</button>
						{/* Dropdown Menu */}
						{showUserMenu && (
							<div className="absolute right-0 mt-2 w-48 bg-white rounded-lg shadow-lg py-2 z-50 border border-gray-100">
								<Link
									href={PROTECTED_ROUTES.PROFILE}
									onClick={() => setShowUserMenu(false)}
									className="flex items-center gap-3 px-4 py-2 text-gray-700 hover:bg-indigo-50 hover:text-indigo-600 transition"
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
											d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
										/>
									</svg>
									<span className="font-medium">Profile</span>
								</Link>
								<button
									onClick={() => {
										setShowUserMenu(false);
										handleLogout();
									}}
									className="w-full flex items-center gap-3 px-4 py-2 text-red-600 hover:bg-red-50 transition"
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
											d="M17 16l4-4m0 0l-4-4m4 4H7m6 4v1a3 3 0 01-3 3H6a3 3 0 01-3-3V7a3 3 0 013-3h4a3 3 0 013 3v1"
										/>
									</svg>
									<span className="font-medium">Logout</span>
								</button>
							</div>
						)}
					</div>
				</div>
			</header>
		</SocketProvider>
	);
}
