'use client';

import { useAuth } from '@/lib/auth-context';
import { useRouter } from 'next/navigation';
import { useEffect, useState } from 'react';
import Link from 'next/link';
import { useHeartbeat } from '@/hooks/useHeartbeat';

interface Friend {
	id: string;
	username: string;
	fullName?: string;
	avatar?: string;
	isOnline: boolean;
	lastSeen: Date;
}

export default function DashboardPage() {
	const { user, loading, logout } = useAuth();
	const router = useRouter();
	const [friends, setFriends] = useState<Friend[]>([]);
	const [loadingFriends, setLoadingFriends] = useState(true);

	// Local Search state (Friends only)
	const [localSearchQuery, setLocalSearchQuery] = useState('');

	// Global Search Modal state
	const [isSearchModalOpen, setIsSearchModalOpen] = useState(false);
	const [globalSearchQuery, setGlobalSearchQuery] = useState('');
	const [globalSearchResults, setGlobalSearchResults] = useState<Friend[]>([]);
	const [isGlobalSearching, setIsGlobalSearching] = useState(false);
	const [globalSearchPage, setGlobalSearchPage] = useState(1);
	const [hasMoreGlobalResults, setHasMoreGlobalResults] = useState(false);

	// Send heartbeat every 2 minutes to keep user online
	useHeartbeat();

	useEffect(() => {
		if (!loading && !user) {
			router.push('/login');
		}
	}, [user, loading, router]);

	useEffect(() => {
		if (user) {
			loadFriends();
		}
	}, [user]);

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
		<div className="min-h-screen bg-linear-to-br from-indigo-100 via-purple-50 to-pink-100">
			{/* Header */}
			<header className="glass sticky top-0 z-50 shadow-sm">
				<div className="max-w-7xl mx-auto px-4 sm:px-6 py-3 sm:py-4 flex items-center justify-between">
					<h1 className="text-lg sm:text-xl lg:text-2xl font-bold bg-clip-text text-transparent bg-linear-to-r from-indigo-600 to-purple-600">
						VietSign Connect
					</h1>
					<div className="flex items-center gap-2 sm:gap-4">
						<Link
							href="/profile"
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
			<div className="max-w-7xl mx-auto px-4 sm:px-6 py-4 sm:py-8">
				<div className="grid grid-cols-1 lg:grid-cols-3 gap-4 sm:gap-6 lg:gap-8">
					{/* Friends List */}
					<div className="lg:col-span-1 glass rounded-2xl sm:rounded-3xl shadow-xl p-4 sm:p-6 h-[calc(100vh-12rem)] sm:h-[calc(100vh-10rem)] lg:h-[calc(100vh-8rem)] overflow-hidden flex flex-col animate-slide-up">
						<div className="flex items-center justify-between mb-4 sm:mb-6">
							<h2 className="text-xl sm:text-2xl font-bold text-gray-800">
								Conversations
							</h2>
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
										className="flex items-center gap-3 sm:gap-4 p-3 sm:p-4 hover:bg-indigo-50 rounded-xl sm:rounded-2xl transition duration-200 group animate-fade-in"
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
												<span className="text-xs text-gray-400 ml-2">
													12:30 PM
												</span>
											</div>
											<p className="text-xs sm:text-sm text-gray-500 truncate group-hover:text-indigo-500/70 transition">
												Click to start chatting...
											</p>
										</div>
									</Link>
								))
							)}
						</div>
					</div>

					{/* Welcome / Empty State */}
					<div className="lg:col-span-2 flex items-center justify-center glass rounded-2xl sm:rounded-3xl shadow-xl p-6 sm:p-8 animate-slide-up animate-delay-200">
						<div className="text-center max-w-md">
							<div className="w-24 h-24 sm:w-32 sm:h-32 bg-indigo-100 rounded-full flex items-center justify-center mx-auto mb-4 sm:mb-6 animate-bounce">
								<span className="text-5xl sm:text-6xl">🤟</span>
							</div>
							<h2 className="text-2xl sm:text-3xl font-bold text-gray-800 mb-3 sm:mb-4">
								Welcome back, {user.username}!
							</h2>
							<p className="text-gray-600 text-base sm:text-lg mb-6 sm:mb-8 px-4">
								Select a conversation from the list to start chatting or video
								calling with sign language support.
							</p>
							<div className="grid grid-cols-2 gap-3 sm:gap-4">
								<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
									<div className="text-xl sm:text-2xl mb-1 sm:mb-2">📹</div>
									<div className="font-semibold text-sm sm:text-base text-gray-800">
										Video Call
									</div>
								</div>
								<div className="p-3 sm:p-4 bg-white/50 rounded-xl">
									<div className="text-xl sm:text-2xl mb-1 sm:mb-2">🤖</div>
									<div className="font-semibold text-sm sm:text-base text-gray-800">
										AI Translation
									</div>
								</div>
							</div>
						</div>
					</div>
				</div>
			</div>

			{/* Global Search Modal */}
			{isSearchModalOpen && (
				<div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-fade-in">
					<div className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-scale-in">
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
												<div className="w-10 h-10 bg-gradient-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-sm">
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
		</div>
	);
}
