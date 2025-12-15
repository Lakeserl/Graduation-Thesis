'use client';

import { useAuth } from '@/lib/auth-context';
import { useRouter, useParams } from 'next/navigation';
import { useEffect, useState, useRef, useCallback } from 'react';
import Link from 'next/link';
import HandTracking from '@/components/HandTracking';
import { useWebSocket } from '@/hooks/useWebSocket';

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
	isOnline: boolean;
	friendshipStatus?: 'PENDING' | 'ACCEPTED' | 'REJECTED' | 'BLOCKED' | 'NONE';
}

export default function MessagesPage() {
	const { user, loading } = useAuth();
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
				setFriend((prev) =>
					prev ? { ...prev, friendshipStatus: 'PENDING' } : null
				);
			}
		} catch (error) {
			console.error('Failed to send friend request:', error);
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

		try {
			const res = await fetch(`/api/messages/${friendId}`, {
				method: 'POST',
				headers: { 'Content-Type': 'application/json' },
				body: JSON.stringify({ content: newMessage, type: 'TEXT' }),
			});

			if (res.ok) {
				const data = await res.json();
				setMessages((prev) => [...prev, data.message]);
				setNewMessage('');
			}
		} catch (error) {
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
		url: process.env.NEXT_PUBLIC_BACKEND_WS_URL || 'ws://localhost:8000',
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
			<div className="min-h-screen flex items-center justify-center">
				<div className="text-xl">Loading...</div>
			</div>
		);
	}

	if (!user) {
		return null;
	}

	return (
		<div className="min-h-screen bg-gray-100 flex flex-col">
			{/* Header */}
			<header className="bg-white shadow-sm">
				<div className="max-w-7xl mx-auto px-4 py-4 flex items-center justify-between">
					<Link
						href="/dashboard"
						className="text-2xl font-bold text-indigo-600"
					>
						VietSign Connect
					</Link>
					<div className="flex items-center gap-4">
						{friend && (
							<div className="flex items-center gap-2">
								<div className="w-8 h-8 bg-indigo-600 rounded-full flex items-center justify-center text-white font-semibold">
									{friend.username[0].toUpperCase()}
								</div>
								<span className="font-medium">
									{friend.fullName || friend.username}
								</span>
								{friend.isOnline && (
									<span className="w-2 h-2 bg-green-500 rounded-full"></span>
								)}
								{friend.friendshipStatus === 'NONE' && (
									<button
										onClick={sendFriendRequest}
										disabled={sendingRequest}
										className="ml-2 px-3 py-1 text-sm bg-indigo-100 text-indigo-600 rounded-full hover:bg-indigo-200 transition disabled:opacity-50"
									>
										{sendingRequest ? 'Sending...' : 'Add Friend'}
									</button>
								)}
								{friend.friendshipStatus === 'PENDING' && (
									<span className="ml-2 px-3 py-1 text-sm bg-gray-100 text-gray-600 rounded-full">
										Request Sent
									</span>
								)}
							</div>
						)}
						<button
							onClick={() => setInCall(!inCall)}
							disabled={friend?.friendshipStatus !== 'ACCEPTED'}
							className={`px-4 py-2 rounded-lg font-semibold transition ${
								inCall
									? 'bg-red-600 text-white hover:bg-red-700'
									: friend?.friendshipStatus === 'ACCEPTED'
										? 'bg-green-600 text-white hover:bg-green-700'
										: 'bg-gray-300 text-gray-500 cursor-not-allowed'
							}`}
							title={
								friend?.friendshipStatus !== 'ACCEPTED'
									? 'Add friend to start video call'
									: ''
							}
						>
							{inCall ? 'End Call' : 'Start Video Call'}
						</button>
					</div>
				</div>
			</header>

			{/* Main Content */}
			<div className="flex-1 flex overflow-hidden">
				{/* Messages Section */}
				<div className="flex-1 flex flex-col">
					{/* Messages Container */}
					<div
						ref={messagesContainerRef}
						className="flex-1 overflow-y-auto p-4 space-y-4"
					>
						{loadingMessages ? (
							<div className="text-center py-8 text-gray-500">
								Loading messages...
							</div>
						) : (
							<>
								{/* Load More Trigger */}
								{hasMore && (
									<div ref={loadMoreTriggerRef} className="text-center py-2">
										{loadingMore ? (
											<div className="text-gray-500">
												Loading more messages...
											</div>
										) : (
											<button
												onClick={loadMoreMessages}
												className="text-indigo-600 hover:text-indigo-700 font-medium"
											>
												Load older messages
											</button>
										)}
									</div>
								)}

								{messages.length === 0 ? (
									<div className="text-center py-8 text-gray-500">
										No messages yet. Start the conversation!
									</div>
								) : (
									messages.map((message) => (
										<div
											key={message.id}
											className={`flex ${
												message.senderId === user.id
													? 'justify-end'
													: 'justify-start'
											}`}
										>
											<div
												className={`max-w-xs lg:max-w-md px-4 py-2 rounded-lg ${
													message.senderId === user.id
														? 'bg-indigo-600 text-white'
														: 'bg-white text-gray-800'
												}`}
											>
												<div className="text-sm">{message.content}</div>
												<div
													className={`text-xs mt-1 ${
														message.senderId === user.id
															? 'text-indigo-200'
															: 'text-gray-500'
													}`}
												>
													{new Date(message.createdAt).toLocaleTimeString()}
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
					<div className="bg-white border-t p-4">
						<div className="flex gap-2">
							<input
								type="text"
								value={newMessage}
								onChange={(e) => setNewMessage(e.target.value)}
								onKeyPress={handleKeyPress}
								placeholder="Type a message..."
								className="flex-1 px-4 py-3 border border-gray-300 rounded-lg focus:ring-2 focus:ring-indigo-500 focus:border-transparent text-black"
							/>
							<button
								onClick={sendMessage}
								className="px-6 py-3 bg-indigo-600 text-white rounded-lg font-semibold hover:bg-indigo-700 transition"
							>
								Send
							</button>
						</div>
					</div>
				</div>

				{/* Video Call Section */}
				{inCall && (
					<div className="w-full lg:w-1/2 bg-gray-900 p-4 flex flex-col">
						<div className="flex-1 mb-4">
							<HandTracking
								enabled={inCall}
								onLandmarksDetected={handleLandmarksDetected}
							/>
						</div>

						{/* Sign Language Translation */}
						{signLanguageText && (
							<div className="bg-white rounded-lg p-4 mt-4">
								<h3 className="font-bold text-lg mb-2">
									Sign Language Translation
								</h3>
								<p className="text-gray-800">{signLanguageText}</p>
							</div>
						)}

						{/* WebSocket Status */}
						<div className="mt-2 text-center">
							<span
								className={`text-sm ${webSocket.isConnected ? 'text-green-400' : 'text-red-400'}`}
							>
								{webSocket.isConnected
									? '● Connected to AI Backend'
									: '● Disconnected'}
							</span>
						</div>
					</div>
				)}
			</div>
		</div>
	);
}
