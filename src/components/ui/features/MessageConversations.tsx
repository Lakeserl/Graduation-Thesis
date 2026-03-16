'use client';

import { useAppSelector } from '@/redux/hooks';
import Link from 'next/link';
import { useState } from 'react';
import { CommunitySVG } from '../../svg/CommunitySVG';
import { CrossSignSVG } from '../../svg/CrossSignSVG';
import { SearchInput } from '../atoms/SearchInput';
import { AvatarFrame } from '../display/AvatarFrame';
import { FriendRequestsModal } from './FriendRequestsModal';

interface MessageConversationsProps {
	selectedUserId?: string;
	onFriendClick?: () => void;
}

export function MessageConversations({
	selectedUserId,
	onFriendClick,
}: MessageConversationsProps) {
	const { conversations, isLoading: isConversationsLoading } = useAppSelector(
		(state) => state.conversations
	);
	const users = useAppSelector((state) => state.users.value);
	const friendRequestCount = useAppSelector(
		(state) => Object.keys(state.friends.requests).length
	);

	// todo: make search conversations/friends, friend requests, find friends, etc.

	const [localSearchQuery, setLocalSearchQuery] = useState('');
	const [isRequestsModalOpen, setIsRequestsModalOpen] = useState(false);

	// Stringify friend request count for badge, with max display of "99+"
	const friendRequestBadge =
		friendRequestCount > 99
			? '99+'
			: friendRequestCount > 0
				? String(friendRequestCount)
				: null;

	return (
		<>
			<div
				className={`${selectedUserId ? 'hidden lg:flex' : 'flex'} glass rounded-2xl sm:rounded-3xl shadow-xl p-4 sm:p-5 flex-col animate-slide-up h-[calc(100vh-7rem)] sm:h-[calc(100vh-10rem)] overflow-hidden`}
			>
				<div className="flex items-center justify-between mb-4 sm:mb-6">
					<h2 className="text-xl sm:text-2xl font-bold text-gray-800">
						Conversations
					</h2>

					{/* Friend buttons */}
					<div className="flex items-center gap-2">
						{/* Friend request */}
						<button
							onClick={() => setIsRequestsModalOpen(true)}
							className="p-2 hover:bg-gray-200 rounded-full text-indigo-600 transition relative"
							title="Friend requests"
						>
							<CommunitySVG />
							{friendRequestBadge !== null && (
								<span className="absolute -top-1 -right-1 bg-red-500 text-white text-xs font-bold rounded-full min-w-5 h-5 px-1 flex items-center justify-center animate-pulse">
									{friendRequestBadge}
								</span>
							)}
						</button>
						{/* Find a friend */}
						<button
							onClick={() => {
								// setIsSearchModalOpen(true);
							}}
							className="p-2 hover:bg-gray-200 rounded-full text-indigo-600 transition"
							title="Find new friends"
						>
							<CrossSignSVG />
						</button>
					</div>
				</div>

				{/* Search Input */}
				<SearchInput
					value={localSearchQuery}
					onChange={setLocalSearchQuery}
					className="mb-4"
					placeholder="Search conversations.."
				/>

				{/* Conversations */}
				<div className="flex-1 overflow-y-auto pr-2 space-y-2 custom-scrollbar min-h-0">
					{isConversationsLoading ? (
						<div className="text-center py-8 text-gray-500 animate-pulse">
							Loading conversations...
						</div>
					) : // If no conversations, show empty state
					conversations.length === 0 ? (
						<div className="text-center py-8 sm:py-12">
							<div className="text-5xl sm:text-6xl mb-3 sm:mb-4">👋</div>
							<p className="text-sm sm:text-base text-gray-500 mb-3 sm:mb-4">
								{localSearchQuery
									? 'No conversations found'
									: 'No conversations yet'}
							</p>
							<button
								onClick={() => {
									// setIsSearchModalOpen(true);
								}}
								className="px-5 sm:px-6 py-2 text-sm sm:text-base bg-indigo-600 text-white rounded-full hover:bg-indigo-700 transition shadow-md"
							>
								Find Friends
							</button>
						</div>
					) : (
						conversations.map((conversation, index) => {
							/**
							 * Determine inline message content based on type.
							 */
							let inlineMessageContent: string;
							let lastMessageDate: string | null = null;
							if (
								typeof conversation.lastMessage === 'undefined' ||
								conversation.lastMessage === null
							) {
								inlineMessageContent =
									'*This is the beginning of your conversation*';
							} else {
								// Determine content based on message type
								switch (conversation.lastMessage.type) {
									case 'TEXT':
										inlineMessageContent =
											conversation.lastMessage.content ?? '*Empty message*';
										break;
									case 'VIDEO':
										inlineMessageContent = '📹 Video message';
										break;
									default:
										inlineMessageContent = '';
								}
								if (conversation.lastMessage.sentByUser)
									inlineMessageContent = `You: ${inlineMessageContent}`;

								/**
								 * Format last message date.
								 */
								lastMessageDate = new Date(
									conversation.lastMessage.createdAt
								).toLocaleTimeString([], {
									hour: '2-digit',
									minute: '2-digit',
								});
							}

							const user = users[conversation.userId];

							/**
							 * Full name.
							 */
							const fullName =
								`${user?.firstName ?? ''} ${user?.lastName ?? ''}`.trim() ||
								'User';

							return (
								<Link
									key={conversation.userId}
									href={`/messages/${conversation.userId}`}
									onClick={onFriendClick}
									className={`flex items-center gap-3 sm:gap-4 p-3 sm:p-4 rounded-xl sm:rounded-2xl transition duration-200 group animate-fade-in ${
										selectedUserId === conversation.userId
											? 'bg-indigo-100 border-l-4 border-indigo-500'
											: 'hover:bg-indigo-50'
									}`}
									style={{ animationDelay: `${index * 50}ms` }}
								>
									<div className="relative">
										<AvatarFrame
											avatarUrl={user.avatar}
											username={fullName}
											frameWidth={10}
										/>
										{/* {conversation.isOnline && (
									<div className="absolute bottom-0 right-0 w-3.5 h-3.5 bg-green-500 border-2 border-white rounded-full shadow-sm"></div>
								)} */}
									</div>
									<div className="flex-1 min-w-0">
										<div className="flex justify-between items-baseline">
											<h3 className="text-sm sm:text-base font-semibold text-gray-900 truncate group-hover:text-indigo-700 transition">
												{fullName}
											</h3>
											{lastMessageDate && (
												<span className="text-xs text-gray-400 ml-2 shrink-0">
													{lastMessageDate}
												</span>
											)}
										</div>
										<p className="text-xs sm:text-sm text-gray-500 truncate group-hover:text-indigo-500/70 transition">
											{inlineMessageContent}
										</p>
									</div>
								</Link>
							);
						})
					)}
				</div>
			</div>

			<FriendRequestsModal
				isOpen={isRequestsModalOpen}
				onClose={() => setIsRequestsModalOpen(false)}
			/>
		</>
	);
}
