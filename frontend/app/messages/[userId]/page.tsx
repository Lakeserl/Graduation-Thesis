'use client';

import { useAuth } from '@/lib/auth-context';
import { useSocket } from '@/lib/socket-context';
import { useRouter, useParams } from 'next/navigation';
import { useEffect, useState, useRef, useCallback } from 'react';
import HandTracking from '@/components/HandTracking';
import { useWebSocket } from '@/hooks/useWebSocket';
import ConfirmationModal from '@/components/modals/ConfirmationModal';

interface Message {
	id: string;
	content: string;
	type: string;
	senderId: string;
	createdAt: string;
	sender: {
		id: string;
		username: string;
	};
}

interface Friend {
	id: string;
	username: string;
	fullName?: string;
	avatar?: string;
	isOnline: boolean;
	bio?: string;
	dob?: string;
	friendshipStatus?: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'BLOCKED' | 'NONE';
	friendshipId?: string;
	isSender?: boolean;
	isReceiver?: boolean;
}

export default function MessagesPage() {
	const { user, loading } = useAuth();
	const { socket, isConnected } = useSocket();
	const router = useRouter();
	const params = useParams();
	const friendId = params.userId as string;

	const [friend, setFriend] = useState<Friend | null>(null);
	const [messages, setMessages] = useState<Message[]>([]);
	const [newMessage, setNewMessage] = useState('');
	const [loadingMessages, setLoadingMessages] = useState(true);
	const [loadingMore, setLoadingMore] = useState(false);
	const [hasMore, setHasMore] = useState(false);
	const [cursor, setCursor] = useState<string | null>(null);
	const [inCall, setInCall] = useState(false);
	const [signLanguageText, setSignLanguageText] = useState('');
	const [sendingRequest, setSendingRequest] = useState(false);
	const [isInfoModalOpen, setIsInfoModalOpen] = useState(false);
	const [confirmModal, setConfirmModal] = useState<{
		isOpen: boolean;
		type: 'remove' | 'block' | 'unblock' | null;
	}>({ isOpen: false, type: null });

	const messagesEndRef = useRef<HTMLDivElement>(null);
	const messagesContainerRef = useRef<HTMLDivElement>(null);
	const observerRef = useRef<IntersectionObserver | null>(null);
	const loadMoreTriggerRef = useRef<HTMLDivElement>(null);
	const scrollToBottom = () => {
		messagesEndRef.current?.scrollIntoView({ behavior: 'smooth' });
	};

	useEffect(() => {
		scrollToBottom();
	}, [messages]);

	useEffect(() => {
		if (!loading && !user) {
			router.push('/login');
		}
	}, [user, loading, router]);

	const loadFriend = useCallback(async () => {
		try {
			const res = await fetch(`/api/users/${friendId}`);
			if (res.ok) {
				const data = await res.json();
				setFriend({
					...data.user,
					friendshipStatus: data.friendshipStatus,
					friendshipId: data.friendshipId,
					isSender: data.isSender,
					isReceiver: data.isReceiver,
					isOnline: false, // We'll update this via websocket or another mechanism if needed
				});
			}
		} catch (error) {
			console.error('Failed to load friend:', error);
		}
	}, [friendId]);

	const sendFriendRequest = async () => {
		if (!friend) return;
		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/request', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ receiverId: friend.id }),
			});
			if (res.ok) {
				await loadFriend();
			}
		} catch (error) {
			console.error('Failed to send friend request:', error);
		} finally {
			setSendingRequest(false);
		}
	};

	const acceptFriendRequest = async () => {
		if (!friend?.friendshipId) return;
		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/accept', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ requestId: friend.friendshipId }),
			});
			if (res.ok) {
				await loadFriend();
				// Notify ChatSidebar to refresh friends list
				window.dispatchEvent(new Event('friendRequestAccepted'));
			}
		} catch (error) {
			console.error('Failed to accept friend request:', error);
		} finally {
			setSendingRequest(false);
		}
	};

	const rejectFriendRequest = async () => {
		if (!friend?.friendshipId) return;
		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/reject', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ requestId: friend.friendshipId }),
			});
			if (res.ok) {
				await loadFriend();
			}
		} catch (error) {
			console.error('Failed to reject friend request:', error);
		} finally {
			setSendingRequest(false);
		}
	};

	const blockUser = async () => {
		if (!friend?.id) return;

		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/block', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ userId: friend.id }),
			});
			if (res.ok) {
				await loadFriend();
				setIsInfoModalOpen(false);
				setConfirmModal({ isOpen: false, type: null });
				// Notify ChatSidebar to refresh friends list
				window.dispatchEvent(new Event('friendRequestAccepted'));
			}
		} catch (error) {
			console.error('Failed to block user:', error);
		} finally {
			setSendingRequest(false);
		}
	};

	const removeFriend = async () => {
		if (!friend?.friendshipId) return;

		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/remove', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ friendshipId: friend.friendshipId }),
			});
			if (res.ok) {
				await loadFriend();
				setIsInfoModalOpen(false);
				setConfirmModal({ isOpen: false, type: null });
				// Notify ChatSidebar to refresh friends list
				window.dispatchEvent(new Event('friendRequestAccepted'));
			} else {
				const error = await res.json();
				alert(error.error || 'Failed to remove friend');
			}
		} catch (error) {
			console.error('Failed to remove friend:', error);
			alert('Failed to remove friend. Please try again.');
		} finally {
			setSendingRequest(false);
		}
	};

	const unblockUser = async () => {
		if (!friend?.friendshipId) return;

		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/unblock', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ friendshipId: friend.friendshipId }),
			});
			if (res.ok) {
				await loadFriend();
				setIsInfoModalOpen(false);
				setConfirmModal({ isOpen: false, type: null });
				// Notify ChatSidebar to refresh friends list
				window.dispatchEvent(new Event('friendRequestAccepted'));
			} else {
				const error = await res.json();
				alert(error.error || 'Failed to unblock user');
			}
		} catch (error) {
			console.error('Failed to unblock user:', error);
			alert('Failed to unblock user. Please try again.');
		} finally {
			setSendingRequest(false);
		}
	};

	const cancelFriendRequest = async () => {
		if (!friend?.friendshipId) return;
		setSendingRequest(true);
		try {
			const res = await fetch('/api/friends/reject', {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ requestId: friend.friendshipId }),
			});
			if (res.ok) {
				await loadFriend();
			}
		} catch (error) {
			console.error('Failed to cancel friend request:', error);
		} finally {
			setSendingRequest(false);
		}
	};

	const loadMessages = useCallback(async () => {
		try {
			const res = await fetch(`/api/messages/${friendId}?limit=50`);
			if (res.ok) {
				const data = await res.json();
				setMessages(data.messages);
				setHasMore(data.hasMore);
				setCursor(data.nextCursor);
			}
		} catch (error) {
			console.error('Failed to load messages:', error);
		} finally {
			setLoadingMessages(false);
		}
	}, [friendId]);

	const loadMoreMessages = useCallback(async () => {
		if (!cursor || loadingMore) return;

		setLoadingMore(true);
		try {
			const res = await fetch(
				`/api/messages/${friendId}?limit=50&cursor=${cursor}`
			);
			if (res.ok) {
				const data = await res.json();
				setMessages((prev) => [...data.messages, ...prev]);
				setHasMore(data.hasMore);
				setCursor(data.nextCursor);
			}
		} catch (error) {
			console.error('Failed to load more messages:', error);
		} finally {
			setLoadingMore(false);
		}
	}, [friendId, cursor, loadingMore]);

	useEffect(() => {
		if (user && friendId) {
			loadMessages();
			loadFriend();
		}
	}, [user, friendId, loadMessages, loadFriend]);

	// Socket.IO: Join room and listen for new messages
	useEffect(() => {
		if (!socket || !isConnected || !user || !friendId) return;

		// Join the conversation room
		socket.emit('join-conversation', { userId: user.id, friendId });

		// Listen for new messages
		const handleNewMessage = (data: { message: Message }) => {
			const message = data.message;
			// Don't add messages sent by current user (already added via optimistic UI)
			if (message.senderId === user.id) return;

			setMessages((prev) => {
				// Avoid duplicates
				if (prev.some((m) => m.id === message.id)) return prev;
				return [...prev, message];
			});
		};

		socket.on('new-message', handleNewMessage);

		// Listen for friend online status
		const handleUserOnline = (data: { userId: string }) => {
			if (data.userId === friendId) {
				setFriend((prev) => (prev ? { ...prev, isOnline: true } : null));
			}
		};

		const handleUserOffline = (data: { userId: string }) => {
			if (data.userId === friendId) {
				setFriend((prev) => (prev ? { ...prev, isOnline: false } : null));
			}
		};

		socket.on('user-online', handleUserOnline);
		socket.on('user-offline', handleUserOffline);

		return () => {
			socket.off('new-message', handleNewMessage);
			socket.off('user-online', handleUserOnline);
			socket.off('user-offline', handleUserOffline);
			socket.emit('leave-conversation', { userId: user.id, friendId });
		};
	}, [socket, isConnected, user, friendId]);

	// Setup Intersection Observer for lazy loading
	useEffect(() => {
		if (!loadMoreTriggerRef.current) return;

		observerRef.current = new IntersectionObserver(
			(entries) => {
				if (entries[0].isIntersecting && hasMore && !loadingMore) {
					loadMoreMessages();
				}
			},
			{ threshold: 0.1 }
		);

		observerRef.current.observe(loadMoreTriggerRef.current);

		return () => {
			if (observerRef.current) {
				observerRef.current.disconnect();
			}
		};
	}, [hasMore, loadingMore, loadMoreMessages]);

	const sendMessage = async () => {
		if (!newMessage.trim()) return;

		const messageContent = newMessage;
		const tempId = Date.now().toString();
		const optimisticMessage: Message = {
			id: tempId,
			content: messageContent,
			type: 'TEXT',
			senderId: user!.id,
			createdAt: new Date().toISOString(),
			sender: {
				id: user!.id,
				username: user!.username,
			},
		};

		// Optimistic UI update
		setMessages((prev) => [...prev, optimisticMessage]);
		setNewMessage('');

		try {
			const res = await fetch(`/api/messages/${friendId}`, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ content: messageContent, type: 'TEXT' }),
			});

			if (res.ok) {
				const data = await res.json();
				// API already emitted the event via Socket.IO
				// Replace optimistic message with real one
				setMessages((prev) =>
					prev.map((m) => (m.id === tempId ? data.message : m))
				);
			} else {
				// Remove optimistic message and restore text on error
				setMessages((prev) => prev.filter((m) => m.id !== tempId));
				setNewMessage(messageContent);
				console.error('Failed to send message');
			}
		} catch (error) {
			// Remove optimistic message and restore text on error
			setMessages((prev) => prev.filter((m) => m.id !== tempId));
			setNewMessage(messageContent);
			console.error('Failed to send message:', error);
		}
	};

	const handleKeyPress = (e: React.KeyboardEvent) => {
		if (e.key === 'Enter' && !e.shiftKey) {
			e.preventDefault();
			sendMessage();
		}
	};

	const handleSignLanguageReceived = useCallback((data: unknown) => {
		// Update sign language text from backend
		if (typeof data === 'object' && data !== null && 'text' in data) {
			setSignLanguageText(data.text as string);
		}
	}, []);

	const webSocket = useWebSocket({
		url: process.env.NEXT_PUBLIC_BACKEND_WS_URL || 'ws://localhost:3000',
		userId: user?.id || '',
		roomId: `${user?.id}-${friendId}`,
		onSignLanguage: handleSignLanguageReceived,
	});

	const handleLandmarksDetected = useCallback(
		(landmarks: number[][]) => {
			// Send landmarks through WebSocket - webSocket state is used inside
			if (inCall && webSocket.isConnected) {
				webSocket.sendLandmarks(landmarks);
			}
		},
		[inCall, webSocket]
	);

	if (loading) {
		return (
			<div className="h-full flex items-center justify-center">
				<div className="animate-spin rounded-full h-12 w-12 border-t-4 border-b-4 border-indigo-500"></div>
			</div>
		);
	}

	if (!user) {
		return null;
	}

	return (
		<div className="glass rounded-2xl sm:rounded-3xl shadow-xl flex flex-col overflow-hidden animate-slide-up animate-delay-100 h-full min-h-0">
			{/* Chat Header */}
			<div className="bg-white/80 backdrop-blur-md border-b p-4 flex items-center justify-between shrink-0 z-10">
				<div className="flex items-center gap-3">
					{friend ? (
						<>
							<div className="relative">
								<div className="w-10 h-10 sm:w-12 sm:h-12 bg-linear-to-br from-indigo-500 to-purple-600 rounded-full flex items-center justify-center text-white font-bold shadow-md">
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
									<div className="absolute bottom-0 right-0 w-3 h-3 bg-green-500 border-2 border-white rounded-full shadow-sm"></div>
								)}
							</div>
							<div>
								<h2 className="font-bold text-gray-900 text-base sm:text-lg">
									{friend.fullName || friend.username}
								</h2>
								<div className="flex items-center gap-2">
									<span className="text-xs text-gray-500">
										{friend.isOnline ? 'Active now' : 'Offline'}
									</span>
									{friend.friendshipStatus === 'PENDING' && friend.isSender && (
										<div className="flex items-center gap-2">
											<span className="text-xs bg-yellow-100 text-yellow-700 px-2 py-0.5 rounded-full">
												Request Sent
											</span>
											<button
												onClick={cancelFriendRequest}
												disabled={sendingRequest}
												className="text-xs bg-red-100 text-red-600 px-2 py-0.5 rounded-full hover:bg-red-200 transition disabled:opacity-50"
												title="Cancel friend request"
											>
												Cancel
											</button>
										</div>
									)}
									{friend.friendshipStatus === 'PENDING' &&
										friend.isReceiver && (
											<span className="text-xs bg-blue-100 text-blue-700 px-2 py-0.5 rounded-full">
												Pending Request
											</span>
										)}
								</div>
							</div>
						</>
					) : (
						<div className="animate-pulse flex items-center gap-3">
							<div className="w-10 h-10 bg-gray-200 rounded-full"></div>
							<div className="h-4 w-32 bg-gray-200 rounded"></div>
						</div>
					)}
				</div>

				<div className="flex items-center gap-2">
					{friend?.friendshipStatus === 'NONE' && (
						<button
							onClick={sendFriendRequest}
							disabled={sendingRequest}
							className="px-3 py-1.5 text-sm bg-indigo-100 text-indigo-600 rounded-full hover:bg-indigo-200 transition font-medium disabled:opacity-50"
						>
							{sendingRequest ? 'Sending...' : 'Add Friend'}
						</button>
					)}

					{friend?.friendshipStatus === 'PENDING' && friend.isReceiver && (
						<div className="flex items-center gap-2">
							<button
								onClick={acceptFriendRequest}
								disabled={sendingRequest}
								className="px-3 py-1.5 text-sm bg-green-100 text-green-700 rounded-full hover:bg-green-200 transition font-medium disabled:opacity-50"
							>
								Accept
							</button>
							<button
								onClick={rejectFriendRequest}
								disabled={sendingRequest}
								className="px-3 py-1.5 text-sm bg-gray-100 text-gray-700 rounded-full hover:bg-gray-200 transition font-medium disabled:opacity-50"
							>
								Decline
							</button>
							<button
								onClick={blockUser}
								disabled={sendingRequest}
								className="px-3 py-1.5 text-sm bg-red-100 text-red-600 rounded-full hover:bg-red-200 transition font-medium disabled:opacity-50"
								title="Block user"
							>
								Block
							</button>
						</div>
					)}

					<button
						onClick={() => setInCall(!inCall)}
						disabled={friend?.friendshipStatus !== 'ACCEPTED'}
						className={`p-2 rounded-full transition shadow-sm ${
							inCall
								? 'bg-red-100 text-red-600 hover:bg-red-200'
								: friend?.friendshipStatus === 'ACCEPTED'
									? 'bg-indigo-100 text-indigo-600 hover:bg-indigo-200'
									: 'bg-gray-100 text-gray-400 cursor-not-allowed'
						}`}
						title={
							friend?.friendshipStatus !== 'ACCEPTED'
								? 'Add friend to start video call'
								: inCall
									? 'End Call'
									: 'Start Video Call'
						}
					>
						<svg
							xmlns="http://www.w3.org/2000/svg"
							className="h-6 w-6"
							fill="none"
							viewBox="0 0 24 24"
							stroke="currentColor"
						>
							{inCall ? (
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M16 8l2-2m0 0l2-2m-2 2l-2-2m2 2l2 2M5 3a2 2 0 00-2 2v1c0 8.284 6.716 15 15 15h1a2 2 0 002-2v-3.28a1 1 0 00-.684-.948l-4.493-1.498a1 1 0 00-1.21.502l-1.13 2.257a11.042 11.042 0 01-5.516-5.517l2.257-1.128a1 1 0 00.502-1.21L9.228 3.683A1 1 0 008.279 3H5z"
								/>
							) : (
								<path
									strokeLinecap="round"
									strokeLinejoin="round"
									strokeWidth={2}
									d="M15 10l4.553-2.276A1 1 0 0121 8.618v6.764a1 1 0 01-1.447.894L15 14M5 18h8a2 2 0 002-2V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2z"
								/>
							)}
						</svg>
					</button>

					<button
						onClick={() => setIsInfoModalOpen(true)}
						className="p-2 rounded-full transition shadow-sm bg-gray-100 text-gray-600 hover:bg-gray-200"
						title="View Profile"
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
								d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
							/>
						</svg>
					</button>
				</div>
			</div>

			{/* Main Content Area (Chat + Video) */}
			<div className="flex-1 flex overflow-hidden relative min-h-0">
				{/* Messages Section */}
				<div
					className={`flex-1 flex flex-col min-h-0 ${inCall ? 'hidden lg:flex' : ''}`}
				>
					{/* Messages List */}
					<div
						ref={messagesContainerRef}
						className="flex-1 overflow-y-auto p-4 space-y-4 custom-scrollbar bg-white/50 min-h-0"
					>
						{loadingMessages ? (
							<div className="text-center py-8 text-gray-500 animate-pulse">
								Loading messages...
							</div>
						) : (
							<>
								{/* Load More Trigger */}
								{hasMore && (
									<div ref={loadMoreTriggerRef} className="text-center py-2">
										{loadingMore ? (
											<div className="text-xs text-gray-500">
												Loading more...
											</div>
										) : (
											<button
												onClick={loadMoreMessages}
												className="text-xs text-indigo-600 hover:text-indigo-700 font-medium"
											>
												Load older messages
											</button>
										)}
									</div>
								)}

								{messages.length === 0 ? (
									<div className="text-center py-12">
										<div className="text-4xl mb-3">👋</div>
										<p className="text-gray-500">No messages yet. Say hello!</p>
									</div>
								) : (
									messages.map((message) => (
										<div
											key={message.id}
											className={`flex ${
												message.senderId === user.id
													? 'justify-end'
													: 'justify-start'
											} animate-fade-in`}
										>
											<div
												className={`max-w-[85%] lg:max-w-[70%] px-4 py-2.5 rounded-2xl shadow-sm ${
													message.senderId === user.id
														? 'bg-indigo-600 text-white rounded-br-none'
														: 'bg-white text-gray-800 rounded-bl-none'
												}`}
											>
												<div className="text-sm sm:text-base">
													{message.content}
												</div>
												<div
													className={`text-[10px] sm:text-xs mt-1 text-right ${
														message.senderId === user.id
															? 'text-indigo-200'
															: 'text-gray-400'
													}`}
												>
													{new Date(message.createdAt).toLocaleTimeString([], {
														hour: '2-digit',
														minute: '2-digit',
													})}
												</div>
											</div>
										</div>
									))
								)}
								<div ref={messagesEndRef} />
							</>
						)}
					</div>

					{/* Message Input */}
					<div className="bg-white p-3 sm:p-4 border-t shrink-0">
						<div className="flex gap-2 sm:gap-3">
							<input
								type="text"
								value={newMessage}
								onChange={(e) => setNewMessage(e.target.value)}
								onKeyPress={handleKeyPress}
								placeholder="Type a message..."
								className="flex-1 px-4 py-3 bg-gray-50 border-none rounded-xl focus:ring-2 focus:ring-indigo-500 transition text-black placeholder-gray-400"
							/>
							<button
								onClick={sendMessage}
								disabled={!newMessage.trim()}
								className="px-4 sm:px-6 py-3 bg-indigo-600 text-white rounded-xl font-semibold hover:bg-indigo-700 transition disabled:opacity-50 disabled:cursor-not-allowed shadow-md"
							>
								<svg
									xmlns="http://www.w3.org/2000/svg"
									className="h-5 w-5 sm:h-6 sm:w-6"
									fill="none"
									viewBox="0 0 24 24"
									stroke="currentColor"
								>
									<path
										strokeLinecap="round"
										strokeLinejoin="round"
										strokeWidth={2}
										d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8"
									/>
								</svg>
							</button>
						</div>
					</div>
				</div>

				{/* Video Call Section (Overlay or Split) */}
				{inCall && (
					<div className="absolute inset-0 lg:static lg:w-1/2 bg-gray-900 flex flex-col z-20 animate-slide-in-right">
						<div className="flex-1 relative">
							<HandTracking
								enabled={inCall}
								onLandmarksDetected={handleLandmarksDetected}
							/>
							<button
								onClick={() => setInCall(false)}
								className="absolute top-4 right-4 p-2 bg-black/50 text-white rounded-full hover:bg-black/70 lg:hidden z-30"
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
										d="M6 18L18 6M6 6l12 12"
									/>
								</svg>
							</button>
						</div>

						{/* Sign Language Translation */}
						<div className="p-4 bg-gray-800 border-t border-gray-700">
							<h3 className="font-bold text-white text-sm mb-2 flex items-center gap-2">
								<span className="w-2 h-2 bg-green-500 rounded-full animate-pulse"></span>
								AI Translation
							</h3>
							<div className="bg-gray-700/50 rounded-lg p-3 min-h-15">
								<p className="text-gray-200 text-lg">
									{signLanguageText || (
										<span className="text-gray-500 italic text-sm">
											Waiting for sign language input...
										</span>
									)}
								</p>
							</div>
							<div className="mt-2 text-center">
								<span
									className={`text-xs ${
										webSocket.isConnected ? 'text-green-400' : 'text-red-400'
									}`}
								>
									{webSocket.isConnected
										? 'Connected to AI Backend'
										: 'Disconnected'}
								</span>
							</div>
						</div>
					</div>
				)}
			</div>

			{/* User Info Modal */}
			{isInfoModalOpen && friend && (
				<div
					className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50 backdrop-blur-sm animate-fade-in"
					onClick={() => setIsInfoModalOpen(false)}
				>
					<div
						className="bg-white rounded-2xl shadow-2xl w-full max-w-md overflow-hidden animate-scale-in"
						onClick={(e) => e.stopPropagation()}
					>
						{/* Modal Header */}
						<div className="bg-linear-to-r from-indigo-500 to-purple-600 p-6 text-white relative">
							<button
								onClick={() => setIsInfoModalOpen(false)}
								className="absolute top-4 right-4 p-2 hover:bg-white/20 rounded-full transition"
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
							<div className="flex flex-col items-center">
								<div className="w-24 h-24 bg-white rounded-full flex items-center justify-center text-indigo-600 font-bold text-3xl shadow-lg mb-3">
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
								<h2 className="text-2xl font-bold">
									{friend.fullName || friend.username}
								</h2>
								<p className="text-indigo-100 text-sm">@{friend.username}</p>
							</div>
						</div>

						{/* Modal Body */}
						<div className="p-6 space-y-4">
							{/* Bio Section */}
							<div>
								<h3 className="text-sm font-semibold text-gray-500 uppercase mb-2 flex items-center gap-2">
									<svg
										xmlns="http://www.w3.org/2000/svg"
										className="h-4 w-4"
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
									Bio
								</h3>
								<p className="text-gray-700 bg-gray-50 p-3 rounded-lg">
									{friend.bio || 'No bio available'}
								</p>
							</div>

							{/* Date of Birth */}
							{friend.dob && (
								<div>
									<h3 className="text-sm font-semibold text-gray-500 uppercase mb-2 flex items-center gap-2">
										<svg
											xmlns="http://www.w3.org/2000/svg"
											className="h-4 w-4"
											fill="none"
											viewBox="0 0 24 24"
											stroke="currentColor"
										>
											<path
												strokeLinecap="round"
												strokeLinejoin="round"
												strokeWidth={2}
												d="M8 7V3m8 4V3m-9 8h10M5 21h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v12a2 2 0 002 2z"
											/>
										</svg>
										Date of Birth
									</h3>
									<p className="text-gray-700 bg-gray-50 p-3 rounded-lg">
										{new Date(friend.dob).toLocaleDateString('en-US', {
											year: 'numeric',
											month: 'long',
											day: 'numeric',
										})}
									</p>
								</div>
							)}

							{/* Status Badge */}
							<div>
								<h3 className="text-sm font-semibold text-gray-500 uppercase mb-2 flex items-center gap-2">
									<svg
										xmlns="http://www.w3.org/2000/svg"
										className="h-4 w-4"
										fill="none"
										viewBox="0 0 24 24"
										stroke="currentColor"
									>
										<path
											strokeLinecap="round"
											strokeLinejoin="round"
											strokeWidth={2}
											d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
										/>
									</svg>
									Status
								</h3>
								<div className="flex items-center gap-2">
									<div
										className={`w-3 h-3 rounded-full ${
											friend.isOnline ? 'bg-green-500' : 'bg-gray-400'
										}`}
									></div>
									<span className="text-gray-700">
										{friend.isOnline ? 'Active now' : 'Offline'}
									</span>
								</div>
							</div>

							{/* Friendship Status */}
							<div>
								<h3 className="text-sm font-semibold text-gray-500 uppercase mb-2 flex items-center gap-2">
									<svg
										xmlns="http://www.w3.org/2000/svg"
										className="h-4 w-4"
										fill="none"
										viewBox="0 0 24 24"
										stroke="currentColor"
									>
										<path
											strokeLinecap="round"
											strokeLinejoin="round"
											strokeWidth={2}
											d="M12 4.354a4 4 0 110 5.292M15 21H3v-1a6 6 0 0112 0v1zm0 0h6v-1a6 6 0 00-9-5.197M13 7a4 4 0 11-8 0 4 4 0 018 0z"
										/>
									</svg>
									Friendship
								</h3>
								<span
									className={`inline-block px-3 py-1 rounded-full text-sm font-medium ${
										friend.friendshipStatus === 'ACCEPTED'
											? 'bg-green-100 text-green-700'
											: friend.friendshipStatus === 'PENDING'
												? 'bg-yellow-100 text-yellow-700'
												: friend.friendshipStatus === 'BLOCKED'
													? 'bg-red-100 text-red-700'
													: 'bg-gray-100 text-gray-700'
									}`}
								>
									{friend.friendshipStatus === 'ACCEPTED'
										? 'Friends'
										: friend.friendshipStatus === 'PENDING'
											? 'Request Pending'
											: friend.friendshipStatus === 'BLOCKED'
												? 'Blocked'
												: 'Not Friends'}
								</span>
							</div>

							{/* Action Buttons */}
							<div className="pt-4 border-t space-y-2">
								{/* Remove Friend - Only for accepted friends */}
								{friend.friendshipStatus === 'ACCEPTED' && (
									<button
										onClick={() =>
											setConfirmModal({ isOpen: true, type: 'remove' })
										}
										disabled={sendingRequest}
										className="w-full px-4 py-2.5 bg-yellow-100 text-yellow-700 rounded-lg font-medium hover:bg-yellow-200 transition disabled:opacity-50 flex items-center justify-center gap-2"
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
												d="M13 7a4 4 0 11-8 0 4 4 0 018 0zM9 14a6 6 0 00-6 6v1h12v-1a6 6 0 00-6-6zM21 12h-6"
											/>
										</svg>
										Remove Friend
									</button>
								)}

								{/* Block/Unblock User - Conditional based on who blocked */}
								{friend.friendshipStatus === 'BLOCKED' ? (
									// If current user is the sender (blocker), they can unblock
									friend.isSender ? (
										<button
											onClick={() =>
												setConfirmModal({ isOpen: true, type: 'unblock' })
											}
											disabled={sendingRequest}
											className="w-full px-4 py-2.5 bg-green-100 text-green-700 rounded-lg font-medium hover:bg-green-200 transition disabled:opacity-50 flex items-center justify-center gap-2"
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
													d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
												/>
											</svg>
											Unblock User
										</button>
									) : (
										// If current user is the receiver (blocked), show message
										<div className="w-full px-4 py-2.5 bg-red-50 text-red-700 rounded-lg font-medium flex items-center justify-center gap-2 border border-red-200">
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
													d="M18.364 5.636l-12.728 12.728m0-12.728l12.728 12.728M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
												/>
											</svg>
											You are blocked by this user
										</div>
									)
								) : (
									// Not blocked, show block button
									<button
										onClick={() =>
											setConfirmModal({ isOpen: true, type: 'block' })
										}
										disabled={sendingRequest}
										className="w-full px-4 py-2.5 bg-red-100 text-red-600 rounded-lg font-medium hover:bg-red-200 transition disabled:opacity-50 flex items-center justify-center gap-2"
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
												d="M18.364 5.636l-12.728 12.728m0-12.728l12.728 12.728M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
											/>
										</svg>
										Block User
									</button>
								)}
							</div>
						</div>
					</div>
				</div>
			)}

			{/* Confirmation Modal */}
			{/* Confirmation Modal */}
			<ConfirmationModal
				isOpen={confirmModal.isOpen}
				onClose={() => setConfirmModal({ isOpen: false, type: null })}
				onConfirm={() => {
					if (confirmModal.type === 'remove') {
						removeFriend();
					} else if (confirmModal.type === 'block') {
						blockUser();
					} else if (confirmModal.type === 'unblock') {
						unblockUser();
					}
				}}
				title={
					confirmModal.type === 'remove'
						? 'Remove Friend'
						: confirmModal.type === 'unblock'
							? 'Unblock User'
							: 'Block User'
				}
				message={
					confirmModal.type === 'remove'
						? `Are you sure you want to remove ${friend?.fullName || friend?.username} from your friends list? You can always send a new friend request later.`
						: confirmModal.type === 'unblock'
							? `Are you sure you want to unblock ${friend?.fullName || friend?.username}? They will be able to send you friend requests and messages again.`
							: `Are you sure you want to block ${friend?.fullName || friend?.username}? They won't be able to send you messages or friend requests.`
				}
				confirmText={
					confirmModal.type === 'remove'
						? 'Remove'
						: confirmModal.type === 'unblock'
							? 'Unblock'
							: 'Block'
				}
				cancelText="Cancel"
				confirmButtonClass={
					confirmModal.type === 'remove'
						? 'bg-yellow-600 text-white hover:bg-yellow-700'
						: confirmModal.type === 'unblock'
							? 'bg-green-600 text-white hover:bg-green-700'
							: 'bg-red-600 text-white hover:bg-red-700'
				}
				isLoading={sendingRequest}
			/>
		</div>
	);
}
