'use client';

import { useSmartSearch } from '@/hooks/useSmartSearch';
import { findConversations } from '@/lib/api';
import Constants from '@/lib/constants/Contants';
import { CallMetadata, messageMetadataResolvable } from '@/lib/utilities';
import { Conversation } from '@/redux/conversations/ConversationsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions } from '@/redux/users/UsersSlice';
import Link from 'next/link';
import { useCallback, useState } from 'react';
import { CommunitySVG } from '../../svg/CommunitySVG';
import { CrossSignSVG } from '../../svg/CrossSignSVG';
import { SearchInput } from '../atoms/SearchInput';
import { AvatarFrame } from '../display/AvatarFrame';
import { FindFriendsModal } from './FindFriendsModal';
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

	const dispatch = useAppDispatch();

	const [localSearchQuery, setLocalSearchQuery] = useState('');
	const [mountedAt] = useState(() => Date.now());
	const [isRequestsModalOpen, setIsRequestsModalOpen] = useState(false);
	const [isFindFriendsOpen, setIsFindFriendsOpen] = useState(false);

	/**
	 * Cache-first conversation search.
	 * cacheFilter runs instantly on every keystroke.
	 * fetchFn fires after 700 ms of inactivity, caches new user records, and
	 * returns results in the same Conversation shape used by Redux.
	 */
	const cacheFilter = useCallback(
		(q: string): Conversation[] => {
			const lower = q.toLowerCase();
			return conversations.filter((conv) => {
				const user = users[conv.userId];
				if (!user) return false;
				return `${user.firstName} ${user.lastName}`
					.toLowerCase()
					.includes(lower);
			});
		},
		[conversations, users]
	);

	const fetchFn = useCallback(
		async (q: string): Promise<Conversation[]> => {
			const { data } = await findConversations(q);
			// Cache any new user records returned by the server
			dispatch(usersActions.setUsers(data.conversations));
			return (data.conversations as Array<Record<string, unknown>>).map(
				(c) => ({
					userId: c.userId as string,
					lastMessage: (c.lastMessage as Conversation['lastMessage']) ?? null,
					updatedAt: c.updatedAt as string,
				})
			);
		},
		[dispatch]
	);

	const { results: searchResults, isFetching: isSearchFetching } =
		useSmartSearch<Conversation>({
			query: localSearchQuery,
			cacheFilter,
			fetchFn,
		});

	const isSearchActive = localSearchQuery.trim() !== '';
	const displayedConversations = isSearchActive ? searchResults : conversations;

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
						Tin nhắn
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
							onClick={() => setIsFindFriendsOpen(true)}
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
					placeholder="Tìm kiếm cuộc trò chuyện.."
				/>

				{/* Conversations */}
				<div className="flex-1 overflow-y-auto pr-2 space-y-2 custom-scrollbar min-h-0">
					{!isSearchActive && isConversationsLoading ? (
						<div className="text-center py-8 text-gray-500 animate-pulse">
							Đang tải cuộc trò chuyện...
						</div>
					) : displayedConversations.length === 0 ? (
						isSearchActive && isSearchFetching ? (
							<div className="text-center py-8 text-gray-500 animate-pulse">
								Đang tìm kiếm...
							</div>
						) : (
							<div className="text-center py-8 sm:py-12">
								<div className="text-5xl sm:text-6xl mb-3 sm:mb-4">👋</div>
								<p className="text-sm sm:text-base text-gray-500 mb-3 sm:mb-4">
									{isSearchActive
										? 'Không tìm thấy cuộc trò chuyện'
										: 'Chưa có cuộc trò chuyện'}
								</p>
								{!isSearchActive && (
									<button
										onClick={() => setIsFindFriendsOpen(true)}
										className="px-5 sm:px-6 py-2 text-sm sm:text-base bg-indigo-600 text-white rounded-full hover:bg-indigo-700 transition shadow-md"
									>
										Tìm Bạn Bè
									</button>
								)}
							</div>
						)
					) : (
						<>
							{isSearchActive && isSearchFetching && (
								<div className="text-center py-1 text-xs text-gray-400 animate-pulse">
									Updating results...
								</div>
							)}
							{displayedConversations.map((conversation, index) => {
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
										'*Đây là phần đầu của cuộc trò chuyện*';
								} else {
									// Determine content based on message type
									switch (conversation.lastMessage.type) {
										case 'TEXT':
											inlineMessageContent =
												conversation.lastMessage.content ?? '*Empty message*';
											break;
										case 'VIDEO':
											inlineMessageContent = '📹 Tin nhắn video';
											break;
										case 'CALL': {
											const callMeta = messageMetadataResolvable<CallMetadata>(
												conversation.lastMessage
											);
											const rawStatus = callMeta?.status ?? 'MISSED';
											const effectiveStatus =
												rawStatus === 'MISSED' &&
												callMeta?.startedAt &&
												mountedAt - new Date(callMeta.startedAt).getTime() <
													Constants.CALL_RINGING_TIMEOUT_MS
													? 'RINGING'
													: rawStatus;
											const statusLabels: Record<string, string> = {
												MISSED: 'Nhở',
												RINGING: 'Đang gọi',
												CANCELLED: 'Đã hủy',
												DECLINED: 'Từ chối',
												ANSWERED: 'Đang kết nối',
												COMPLETED: 'Đã kết thúc',
												FAILED: 'Thất bại',
											};
											inlineMessageContent = `📹 Cuộc gọi video · ${statusLabels[effectiveStatus] ?? effectiveStatus}`;
											break;
										}
										default:
											inlineMessageContent = '';
									}
									if (conversation.lastMessage.sentByUser)
										inlineMessageContent = `Bạn: ${inlineMessageContent}`;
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
												avatarUrl={user?.avatar}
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
							})}
						</>
					)}
				</div>
			</div>

			<FriendRequestsModal
				isOpen={isRequestsModalOpen}
				onClose={() => setIsRequestsModalOpen(false)}
			/>
			<FindFriendsModal
				isOpen={isFindFriendsOpen}
				onClose={() => setIsFindFriendsOpen(false)}
			/>
		</>
	);
}
