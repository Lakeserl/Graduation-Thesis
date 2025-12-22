'use client';

import { useEffect, useState } from 'react';
import { useSocket } from '@/lib/socket-context';
import { useAuth } from '@/lib/auth-context';
import Link from 'next/link';

interface Friend {
	id: string;
	username: string;
	fullName?: string;
	avatar?: string;
	isOnline: boolean;
	lastSeen: Date;
	lastMessage?: {
		content: string | null;
		type: string;
		createdAt: string;
		senderId: string;
	};
	updatedAt?: string;
}

interface FriendRequest {
	id: string;
	senderId: string;
	sender: {
		id: string;
		username: string;
		fullName?: string;
		avatar?: string;
	};
	createdAt: string;
}

interface ChatSidebarProps {
	selectedUserId?: string;
	onFriendClick?: () => void;
}

export default function ChatSidebar({
	selectedUserId,
	onFriendClick,
}: ChatSidebarProps) {
	const { socket, isConnected } = useSocket();
	const { user } = useAuth();
	const [friends, setFriends] = useState<Friend[]>([]);
	const [loadingFriends, setLoadingFriends] = useState(true);

	// Friend Requests state
	const [friendRequests, setFriendRequests] = useState<FriendRequest[]>([]);
	const [isRequestsModalOpen, setIsRequestsModalOpen] = useState(false);
	const [loadingRequests, setLoadingRequests] = useState(false);
	const [blockedUsers, setBlockedUsers] = useState<Set<string>>(new Set());
	const [requestsCursor, setRequestsCursor] = useState<string | null>(null);
	const [hasMoreRequests, setHasMoreRequests] = useState(false);
	const [loadingMoreRequests, setLoadingMoreRequests] = useState(false);

	// Local Search state (Friends only)
	const [localSearchQuery, setLocalSearchQuery] = useState('');

	// Global Search Modal state
	const [isSearchModalOpen, setIsSearchModalOpen] = useState(false);
	const [globalSearchQuery, setGlobalSearchQuery] = useState('');
	const [globalSearchResults, setGlobalSearchResults] = useState<Friend[]>([]);
	const [isGlobalSearching, setIsGlobalSearching] = useState(false);
	const [globalSearchPage, setGlobalSearchPage] = useState(1);
	const [hasMoreGlobalResults, setHasMoreGlobalResults] = useState(false);

	useEffect(() => {
		loadFriends();
		loadFriendRequests();

		// Listen for friend request acceptance from other components
		const handleFriendRequestAccepted = () => {
			loadFriends();
			loadFriendRequests();
		};

		window.addEventListener(
			'friendRequestAccepted',
			handleFriendRequestAccepted
		);

		return () => {
			window.removeEventListener(
				'friendRequestAccepted',
				handleFriendRequestAccepted
			);
		};
	}, []);

	// Socket.IO: Listen for real-time friend status and new friend requests
	useEffect(() => {
		if (!socket || !isConnected) return;

		const handleUserOnline = (data: { userId: string }) => {
			setFriends((prev) =>
				prev.map((friend) =>
					friend.id === data.userId ? { ...friend, isOnline: true } : friend
				)
			);
		};

		const handleUserOffline = (data: { userId: string }) => {
			setFriends((prev) =>
				prev.map((friend) =>
					friend.id === data.userId ? { ...friend, isOnline: false } : friend
				)
			);
		};

		const handleNewMessage = (data: {
			message: {
				id: string;
				content: string | null;
				type: string;
				senderId: string;
				receiverId: string;
				createdAt: string;
			};
		}) => {
			const message = data.message;
			const userId = user?.id;
			if (!userId) return;

			// Determine the friend ID (the other person in the conversation)
			const friendId =
				message.senderId === userId ? message.receiverId : message.senderId;

			// Update the friend's last message and move them to the top
			setFriends((prev) => {
				const updatedFriends = prev.map((friend) =>
					friend.id === friendId
						? {
								...friend,
								lastMessage: {
									content: message.content,
									type: message.type,
									createdAt: message.createdAt,
									senderId: message.senderId,
								},
							}
						: friend
				);

				// Sort friends by latest message time
				return updatedFriends.sort((a, b) => {
					const aTime = a.lastMessage
						? new Date(a.lastMessage.createdAt).getTime()
						: 0;
					const bTime = b.lastMessage
						? new Date(b.lastMessage.createdAt).getTime()
						: 0;
					return bTime - aTime;
				});
			});
		};

		const handleNewFriendRequest = () => {
			loadFriendRequests();
		};

		const handleFriendRequestAccepted = () => {
			loadFriends();
			loadFriendRequests();
		};

		socket.on('user-online', handleUserOnline);
		socket.on('user-offline', handleUserOffline);
		socket.on('new-message', handleNewMessage);
		socket.on('new-friend-request', handleNewFriendRequest);
		socket.on('friend-request-accepted', handleFriendRequestAccepted);

		return () => {
			socket.off('user-online', handleUserOnline);
			socket.off('user-offline', handleUserOffline);
			socket.off('new-message', handleNewMessage);
			socket.off('new-friend-request', handleNewFriendRequest);
			socket.off('friend-request-accepted', handleFriendRequestAccepted);
		};
	}, [socket, isConnected, user?.id]);

	// Clear blocked users when modal closes
	useEffect(() => {
		if (!isRequestsModalOpen) {
			setBlockedUsers(new Set());
		}
		// Prevent body scroll when modal is open
		if (isRequestsModalOpen || isSearchModalOpen) {
			document.body.style.overflow = 'hidden';
		} else {
			document.body.style.overflow = 'unset';
		}
		return () => {
			document.body.style.overflow = 'unset';
		};
	}, [isRequestsModalOpen, isSearchModalOpen]);

	const loadFriendRequests = async (reset = true) => {
		if (reset) {
			setLoadingRequests(true);
			setFriendRequests([]);
			setRequestsCursor(null);
		}
		try {
			const res = await fetch('/api/friends/requests?limit=20');
			if (res.ok) {
				const data = await res.json();
				setFriendRequests(data.requests || []);
				setHasMoreRequests(data.hasMore || false);
				setRequestsCursor(data.nextCursor || null);
			}
		} catch (error) {
			console.error('Failed to load friend requests:', error);
		} finally {
			if (reset) setLoadingRequests(false);
		}
	};

	const loadMoreFriendRequests = async () => {
		if (!requestsCursor || loadingMoreRequests) return;

		setLoadingMoreRequests(true);
		try {
			const res = await fetch(
				`/api/friends/requests?limit=20&cursor=${requestsCursor}`
			);
			if (res.ok) {
				const data = await res.json();
				setFriendRequests((prev) => [...prev, ...(data.requests || [])]);
				setHasMoreRequests(data.hasMore || false);
				setRequestsCursor(data.nextCursor || null);
			}
		} catch (error) {
			console.error('Failed to load more friend requests:', error);
		} finally {
			setLoadingMoreRequests(false);
		}
	};

	const acceptFriendRequest = async (requestId: string) => {
		try {
			const res = await fetch('/api/friends/accept', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ requestId }),
			});
			if (res.ok) {
				await loadFriendRequests();
				await loadFriends();
			}
		} catch (error) {
			console.error('Failed to accept friend request:', error);
		}
	};

	const rejectFriendRequest = async (requestId: string) => {
		try {
			const res = await fetch('/api/friends/reject', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ requestId }),
			});
			if (res.ok) {
				await loadFriendRequests();
			}
		} catch (error) {
			console.error('Failed to reject friend request:', error);
		}
	};

	const blockUser = async (userId: string) => {
		if (!confirm('Are you sure you want to block this user?')) return;

		try {
			const res = await fetch('/api/friends/block', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ userId }),
			});
			if (res.ok) {
				await loadFriendRequests();
				setBlockedUsers((prev) => new Set(prev).add(userId));
			}
		} catch (error) {
			console.error('Failed to block user:', error);
		}
	};

	// Debounce global search
	useEffect(() => {
		const timer = setTimeout(() => {
			if (globalSearchQuery.trim()) {
				performGlobalSearch(1);
			} else {
				setGlobalSearchResults([]);
				setIsGlobalSearching(false);
			}
		}, 500);

		return () => clearTimeout(timer);
		// eslint-disable-next-line react-hooks/exhaustive-deps
	}, [globalSearchQuery]);

	const loadFriends = async () => {
		try {
			const res = await fetch('/api/friends');
			if (res.ok) {
				const data = await res.json();
				setFriends(data.friends);
			}
		} catch (error) {
			console.error('Failed to load friends:', error);
		} finally {
			setLoadingFriends(false);
		}
	};

	const performGlobalSearch = async (page: number) => {
		setIsGlobalSearching(true);
		try {
			const res = await fetch(
				`/api/users/search?q=${encodeURIComponent(globalSearchQuery)}&page=${page}&limit=10`
			);
			if (res.ok) {
				const data = await res.json();
				if (page === 1) {
					setGlobalSearchResults(data.users);
				} else {
					setGlobalSearchResults((prev) => [...prev, ...data.users]);
				}
				setHasMoreGlobalResults(data.hasMore);
				setGlobalSearchPage(page);
			}
		} catch (error) {
			console.error('Search failed:', error);
		} finally {
			setIsGlobalSearching(false);
		}
	};

	const loadMoreGlobalResults = () => {
		if (!isGlobalSearching && hasMoreGlobalResults) {
			performGlobalSearch(globalSearchPage + 1);
		}
	};

	// Filter friends based on local search query
	const filteredFriends = friends.filter(
		(friend) =>
			friend.username.toLowerCase().includes(localSearchQuery.toLowerCase()) ||
			(friend.fullName &&
				friend.fullName.toLowerCase().includes(localSearchQuery.toLowerCase()))
	);

	return (
		<>
			<div className="glass rounded-2xl sm:rounded-3xl shadow-xl p-4 sm:p-6 h-full overflow-hidden flex flex-col animate-slide-up">
				<div className="flex items-center justify-between mb-4 sm:mb-6">
					<h2 className="text-xl sm:text-2xl font-bold text-gray-800">
						Conversations
					</h2>
					<div className="flex items-center gap-2">
						<button
							onClick={() => {
								setIsRequestsModalOpen(true);
								loadFriendRequests();
							}}
							className="p-2 hover:bg-indigo-50 rounded-full text-indigo-600 transition relative"
							title="Friend requests"
						>
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className="h-6 w-6"
								fill="none"
								viewBox="0 0 24 24"
								stroke="currentColor"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z"
								/>
							</svg>
							{friendRequests.length > 0 && (
								<span className="absolute -top-1 -right-1 bg-red-500 text-white text-xs font-bold rounded-full h-5 w-5 flex items-center justify-center animate-pulse">
									{friendRequests.length}
								</span>
							)}
						</button>
						<button
							onClick={() => setIsSearchModalOpen(true)}
							className="p-2 hover:bg-indigo-50 rounded-full text-indigo-600 transition"
							title="Find new friends"
						>
							<svg
								xmlns="http://www.w3.org/2000/svg"
								className="h-6 w-6"
								fill="none"
								viewBox="0 0 24 24"
								stroke="currentColor"
							>
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M12 4v16m8-8H4"
								/>
							</svg>
						</button>
					</div>
				</div>

				{/* Search Input */}
				<div className="relative mb-4 sm:mb-6">
					<input
						type="text"
						placeholder="Search conversations..."
						value={localSearchQuery}
						onChange={(e) => setLocalSearchQuery(e.target.value)}
						className="w-full pl-9 sm:pl-10 pr-4 py-2.5 sm:py-3 text-sm sm:text-base bg-gray-50 border-none rounded-xl focus:ring-2 focus:ring-indigo-500 transition text-black"
					/>
					<svg
						xmlns="http://www.w3.org/2000/svg"
						className="h-5 w-5 text-gray-400 absolute left-3 top-3.5"
						fill="none"
						viewBox="0 0 24 24"
						stroke="currentColor"
					>
						<path
							strokeLinecap="round"
							strokeLinejoin="round"
							strokeWidth={2}
							d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
						/>
					</svg>
				</div>

				<div className="flex-1 overflow-y-auto pr-2 space-y-2 custom-scrollbar">
					{loadingFriends ? (
						<div className="text-center py-8 text-gray-500 animate-pulse">
							Loading conversations...
						</div>
					) : filteredFriends.length === 0 ? (
						<div className="text-center py-8 sm:py-12">
							<div className="text-5xl sm:text-6xl mb-3 sm:mb-4">👋</div>
							<p className="text-sm sm:text-base text-gray-500 mb-3 sm:mb-4">
								{localSearchQuery
									? 'No conversations found'
									: 'No conversations yet'}
							</p>
							<button
								onClick={() => setIsSearchModalOpen(true)}
								className="px-5 sm:px-6 py-2 text-sm sm:text-base bg-indigo-600 text-white rounded-full hover:bg-indigo-700 transition shadow-md"
							>
								Find Friends
							</button>
						</div>
					) : (
						filteredFriends.map((friend, index) => (
							<Link
								key={friend.id}
								href={`/messages/${friend.id}`}
								onClick={onFriendClick}
								className={`flex items-center gap-3 sm:gap-4 p-3 sm:p-4 rounded-xl sm:rounded-2xl transition duration-200 group animate-fade-in ${
									selectedUserId === friend.id
										? 'bg-indigo-100 border-l-4 border-indigo-500'
										: 'hover:bg-indigo-50'
								}`}
								style={{ animationDelay: `${index * 50}ms` }}
							>
								<div className="relative">
									<div className="w-10 h-10 sm:w-12 sm:h-12 bg-gradient-to-br from-blue-400 to-indigo-500 rounded-full flex items-center justify-center text-white font-bold text-base sm:text-lg shadow-sm group-hover:scale-105 transition">
										{friend.avatar ? (
											<img
												src={friend.avatar}
												alt={friend.username}
												className="w-full h-full rounded-full object-cover"
											/>
										) : (
											friend.username[0].toUpperCase()
										)}
									</div>
									{friend.isOnline && (
										<div className="absolute bottom-0 right-0 w-3.5 h-3.5 bg-green-500 border-2 border-white rounded-full shadow-sm"></div>
									)}
								</div>
								<div className="flex-1 min-w-0">
									<div className="flex justify-between items-baseline">
										<h3 className="text-sm sm:text-base font-semibold text-gray-900 truncate group-hover:text-indigo-700 transition">
											{friend.fullName || friend.username}
										</h3>
										{friend.lastMessage && (
											<span className="text-xs text-gray-400 ml-2 shrink-0">
												{new Date(
													friend.lastMessage.createdAt
												).toLocaleTimeString([], {
													hour: '2-digit',
													minute: '2-digit',
												})}
											</span>
										)}
									</div>
									<p className="text-xs sm:text-sm text-gray-500 truncate group-hover:text-indigo-500/70 transition">
										{friend.lastMessage
											? friend.lastMessage.type === 'VIDEO'
												? `${friend.lastMessage.senderId === user?.id ? 'You: ' : ''}📹 Video message`
												: friend.lastMessage.type === 'SIGN_LANGUAGE'
													? `${friend.lastMessage.senderId === user?.id ? 'You: ' : ''}👋 Sign language`
													: `${friend.lastMessage.senderId === user?.id ? 'You: ' : ''}${friend.lastMessage.content}`
											: 'Click to start chatting...'}
									</p>
								</div>
							</Link>
						))
					)}
				</div>
			</div>

			{/* Friend Requests Modal */}
			{isRequestsModalOpen && (
				<div
					className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-fade-in"
					onClick={() => setIsRequestsModalOpen(false)}
				>
					<div className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-scale-in max-h-[80vh] flex flex-col">
						<div className="p-4 border-b flex items-center justify-between shrink-0">
							<h3 className="text-lg font-bold text-gray-800">
								Friend Requests
								{friendRequests.length > 0 && (
									<span className="ml-2 text-sm font-normal text-indigo-600">
										({friendRequests.length})
									</span>
								)}
							</h3>
							<button
								onClick={() => setIsRequestsModalOpen(false)}
								className="p-2 hover:bg-gray-100 rounded-full text-gray-500 transition"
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
						</div>

						<div
							className="flex-1 overflow-y-auto p-4"
							style={{ minHeight: '300px' }}
						>
							{loadingRequests ? (
								<div className="text-center py-8 text-gray-500">
									<div className="animate-spin rounded-full h-8 w-8 border-t-2 border-b-2 border-indigo-500 mx-auto"></div>
								</div>
							) : friendRequests.length === 0 ? (
								<div className="text-center py-12">
									<div className="text-5xl mb-3">✉️</div>
									<p className="text-gray-500">No pending friend requests</p>
								</div>
							) : (
								<div className="space-y-3">
									{friendRequests.map((request) => (
										<div
											key={request.id}
											className="bg-gray-50 rounded-xl overflow-hidden hover:bg-gray-100 transition"
										>
											<Link
												href={`/messages/${request.senderId}`}
												onClick={() => setIsRequestsModalOpen(false)}
												className="block p-4 cursor-pointer"
											>
												<div className="flex items-center gap-3 mb-3">
													<div className="w-12 h-12 bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-sm">
														{request.sender.avatar ? (
															<img
																src={request.sender.avatar}
																alt={request.sender.username}
																className="w-full h-full rounded-full object-cover"
															/>
														) : (
															request.sender.username[0].toUpperCase()
														)}
													</div>
													<div className="flex-1 min-w-0">
														<h4 className="font-semibold text-gray-900 truncate">
															{request.sender.fullName ||
																request.sender.username}
														</h4>
														<p className="text-xs text-gray-500">
															@{request.sender.username}
														</p>
														<p className="text-xs text-gray-400 mt-1">
															{new Date(request.createdAt).toLocaleDateString()}
														</p>
													</div>
												</div>
											</Link>

											{blockedUsers.has(request.senderId) ? (
												<div className="px-4 pb-4 space-y-2">
													<div className="text-center py-2 bg-red-50 text-red-700 rounded-lg text-sm font-medium">
														User Blocked
													</div>
													<Link
														href={`/messages/${request.senderId}`}
														onClick={() => setIsRequestsModalOpen(false)}
														className="block w-full px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 transition font-medium text-sm text-center"
													>
														Send Message
													</Link>
												</div>
											) : (
												<div className="px-4 pb-4 flex gap-2">
													<button
														onClick={(e) => {
															e.preventDefault();
															acceptFriendRequest(request.id);
														}}
														className="flex-1 px-4 py-2 bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 transition font-medium text-sm"
													>
														Accept
													</button>
													<button
														onClick={(e) => {
															e.preventDefault();
															rejectFriendRequest(request.id);
														}}
														className="flex-1 px-4 py-2 bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300 transition font-medium text-sm"
													>
														Decline
													</button>
													<button
														onClick={(e) => {
															e.preventDefault();
															blockUser(request.senderId);
														}}
														className="px-4 py-2 bg-red-100 text-red-600 rounded-lg hover:bg-red-200 transition font-medium text-sm"
														title="Block user"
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
																d="M18.364 18.364A9 9 0 005.636 5.636m12.728 12.728A9 9 0 015.636 5.636m12.728 12.728L5.636 5.636"
															/>
														</svg>
													</button>
												</div>
											)}
										</div>
									))}

									{/* Load More Button */}
									{hasMoreRequests && (
										<div className="pt-2">
											<button
												onClick={loadMoreFriendRequests}
												disabled={loadingMoreRequests}
												className="w-full px-4 py-3 bg-indigo-50 text-indigo-600 rounded-lg hover:bg-indigo-100 transition font-medium text-sm disabled:opacity-50"
											>
												{loadingMoreRequests ? (
													<div className="flex items-center justify-center gap-2">
														<div className="animate-spin rounded-full h-4 w-4 border-t-2 border-b-2 border-indigo-600"></div>
														Loading...
													</div>
												) : (
													'Load More'
												)}
											</button>
										</div>
									)}
								</div>
							)}
						</div>
					</div>
				</div>
			)}

			{/* Global Search Modal */}
			{isSearchModalOpen && (
				<div
					className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-fade-in"
					onClick={() => setIsSearchModalOpen(false)}
				>
					<div
						className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-scale-in"
						onClick={(e) => e.stopPropagation()}
					>
						<div className="p-4 border-b flex items-center justify-between">
							<h3 className="text-lg font-bold text-gray-800">Find People</h3>
							<button
								onClick={() => setIsSearchModalOpen(false)}
								className="p-2 hover:bg-gray-100 rounded-full text-gray-500 transition"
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
						</div>
						<div className="p-4">
							<div className="relative mb-4">
								<input
									type="text"
									placeholder="Search by username or email..."
									value={globalSearchQuery}
									onChange={(e) => setGlobalSearchQuery(e.target.value)}
									className="w-full pl-10 pr-4 py-3 bg-gray-50 border-none rounded-xl focus:ring-2 focus:ring-indigo-500 transition text-gray-800"
									autoFocus
								/>
								<svg
									xmlns="http://www.w3.org/2000/svg"
									className="h-5 w-5 text-gray-400 absolute left-3 top-3.5"
									fill="none"
									viewBox="0 0 24 24"
									stroke="currentColor"
								>
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z"
									/>
								</svg>
							</div>

							<div className="max-h-96 overflow-y-auto custom-scrollbar space-y-2">
								{isGlobalSearching ? (
									<div className="text-center py-8 text-gray-500">
										Searching...
									</div>
								) : globalSearchResults.length > 0 ? (
									<>
										{globalSearchResults.map((result) => (
											<Link
												key={result.id}
												href={`/messages/${result.id}`}
												onClick={() => setIsSearchModalOpen(false)}
												className="flex items-center gap-3 p-3 hover:bg-indigo-50 rounded-xl transition group"
											>
												<div className="w-10 h-10 bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-sm">
													{result.avatar ? (
														<img
															src={result.avatar}
															alt={result.username}
															className="w-full h-full rounded-full object-cover"
														/>
													) : (
														result.username[0].toUpperCase()
													)}
												</div>
												<div className="flex-1">
													<h4 className="font-semibold text-gray-900 group-hover:text-indigo-700">
														{result.fullName || result.username}
													</h4>
													<p className="text-xs text-gray-500">
														@{result.username}
													</p>
												</div>
												<button className="p-2 text-indigo-600 hover:bg-indigo-100 rounded-full">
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
															d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
														/>
													</svg>
												</button>
											</Link>
										))}
										{hasMoreGlobalResults && (
											<button
												onClick={loadMoreGlobalResults}
												className="w-full py-2 text-sm text-indigo-600 hover:text-indigo-800 font-medium"
											>
												Load More Results
											</button>
										)}
									</>
								) : globalSearchQuery ? (
									<div className="text-center py-8 text-gray-500">
										No users found
									</div>
								) : (
									<div className="text-center py-8 text-gray-400">
										Type to search for people
									</div>
								)}
							</div>
						</div>
					</div>
				</div>
			)}
		</>
	);
}
