'use client';

import { ConfirmationModal } from '@/components/ui/atoms/ConfirmationModal';
import { AvatarFrame } from '@/components/ui/display/AvatarFrame';
import { useMessages } from '@/hooks/useMessages';
import {
	acceptFriendRequest,
	blockUser,
	cancelFriendRequest,
	rejectFriendRequest,
	removeFriend,
	sendFriendRequest,
	unblockUser,
} from '@/lib/api';
import { fullNameParser } from '@/lib/utilities';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import Link from 'next/link';
import { useState } from 'react';
import { LoadingAnimation } from '../feedback/LoadingAnimation';

interface MessageBoxUserInfoProps {
	userId: string;
	onClose?: () => void;
}

type ConfirmAction =
	| 'addFriend'
	| 'cancelRequest'
	| 'acceptFriend'
	| 'declineFriend'
	| 'removeFriend'
	| 'blockUser'
	| 'unblockUser';

const CONFIRM_CONFIG: Record<
	ConfirmAction,
	{
		title: string;
		description: string;
		confirmText: string;
		variant: 'default' | 'danger';
	}
> = {
	addFriend: {
		title: 'Gửi Lời Mời Kết Bạn',
		description: 'Gửi lời mời kết bạn đến người dùng này?',
		confirmText: 'Gửi lời mời',
		variant: 'default',
	},
	cancelRequest: {
		title: 'Hủy Lời Mời Kết Bạn',
		description: 'Hủy lời mời kết bạn bạn đã gửi?',
		confirmText: 'Hủy lời mời',
		variant: 'danger',
	},
	acceptFriend: {
		title: 'Chấp Nhận Lời Mời Kết Bạn',
		description: 'Chấp nhận lời mời kết bạn của người dùng này?',
		confirmText: 'Chấp nhận',
		variant: 'default',
	},
	declineFriend: {
		title: 'Từ Chối Lời Mời Kết Bạn',
		description: 'Từ chối lời mời kết bạn của người dùng này?',
		confirmText: 'Từ chối',
		variant: 'danger',
	},
	removeFriend: {
		title: 'Xóa Bạn Bè',
		description: 'Bạn có chắc muốn xóa người dùng này khỏi danh sách bạn bè?',
		confirmText: 'Xóa',
		variant: 'danger',
	},
	blockUser: {
		title: 'Chặn Người Dùng',
		description:
			'Bạn có chắc muốn chặn người dùng này? Họ sẽ không thể nhắn tin cho bạn.',
		confirmText: 'Chặn',
		variant: 'danger',
	},
	unblockUser: {
		title: 'Bỏ Chặn Người Dùng',
		description:
			'Bạn có chắc muốn bỏ chặn người dùng này? Họ sẽ có thể nhắn tin cho bạn lại.',
		confirmText: 'Bỏ chặn',
		variant: 'danger',
	},
};

export function MessageUserInfo({ userId, onClose }: MessageBoxUserInfoProps) {
	const dispatch = useAppDispatch();
	const user = useAppSelector((state) => state.users.value[userId]);
	const { requests, sent, friends, blocked } = useAppSelector(
		(state) => state.friends
	);

	const [pendingAction, setPendingAction] = useState<ConfirmAction | null>(
		null
	);
	const [isActing, setIsActing] = useState(false);

	// Hooks useMessages will also fetch if it's blocked / be-blocked,
	// so we can rely on the cached values here without extra loading states
	const { isLoading } = useMessages(userId);

	if (isLoading) {
		return (
			<div className="min-h-84 flex items-center justify-center">
				<LoadingAnimation />
			</div>
		);
	}

	if (!user) return null;

	const requestId = requests[userId];
	const sentRequestId = sent[userId];
	const isFriend = !!friends[userId];
	const isBlocked = !!blocked[userId];
	const hasPendingRequest = !!requestId;
	const hasSentRequest = !!sentRequestId;

	const fullName = fullNameParser(user.firstName, user.lastName);

	const handleConfirm = async () => {
		if (!pendingAction || isActing) return;
		setIsActing(true);
		try {
			switch (pendingAction) {
				case 'addFriend': {
					const res = await sendFriendRequest(userId);
					if (res.ok) {
						const json = await res.json().catch(() => ({}));
						dispatch(
							friendsActions.addOrUpdateSentRequest({
								userId,
								requestId: json?.data?.requestId ?? 'pending',
							})
						);
					}
					break;
				}
				case 'cancelRequest': {
					if (!sentRequestId) break;
					const res = await cancelFriendRequest(sentRequestId);
					if (res.ok) {
						dispatch(friendsActions.removeSentRequest({ userId }));
					}
					break;
				}
				case 'acceptFriend': {
					if (!requestId) break;
					const res = await acceptFriendRequest(requestId);
					if (res.ok) {
						dispatch(friendsActions.removeRequest({ userId }));
						dispatch(friendsActions.addFriends([userId]));
					}
					break;
				}
				case 'declineFriend': {
					if (!requestId) break;
					const res = await rejectFriendRequest(requestId);
					if (res.ok) {
						dispatch(friendsActions.removeRequest({ userId }));
					}
					break;
				}
				case 'removeFriend': {
					const res = await removeFriend(userId);
					if (res.ok) {
						dispatch(friendsActions.removeFriend(userId));
						onClose?.();
					}
					break;
				}
				case 'blockUser': {
					const res = await blockUser(userId);
					if (res.ok) {
						dispatch(friendsActions.setBlocked(userId));
						onClose?.();
					}
					break;
				}
				case 'unblockUser': {
					const res = await unblockUser(userId);
					if (res.ok) {
						dispatch(friendsActions.removeBlocked(userId));
					}
					break;
				}
			}
		} catch (err) {
			console.error(`Failed to perform action "${pendingAction}":`, err);
		} finally {
			setIsActing(false);
			setPendingAction(null);
		}
	};

	return (
		<>
			<div className="flex flex-col items-center gap-4 p-6 w-full max-w-xs sm:max-w-sm">
				{/* Avatar */}
				<AvatarFrame
					avatarUrl={user.avatar}
					frameWidth={24}
					username={user.firstName}
				/>

				{/* Name & Bio */}
				<div className="text-center">
					<p className="text-lg font-bold text-gray-900">{fullName}</p>
					{user.bio ? (
						<p className="text-sm text-gray-500 mt-1 leading-snug">
							{user.bio}
						</p>
					) : (
						<p className="text-xs text-gray-400 mt-1 italic">
							Chưa có giới thiệu
						</p>
					)}
				</div>

				{/* Action buttons */}
				<div className="flex flex-col gap-2 w-full pt-1">
					{/* Message button — always visible */}
					<Link
						href={`/messages/${userId}`}
						onClick={onClose}
						className="w-full py-2 text-sm font-medium rounded-xl bg-indigo-600 text-white hover:bg-indigo-700 transition text-center"
					>
						Nhắn tin
					</Link>
					{isBlocked && (
						<button
							onClick={() => setPendingAction('unblockUser')}
							className="w-full py-2 text-sm font-medium rounded-xl bg-red-50 text-red-600 hover:bg-red-100 transition"
						>
							Bỏ chặn
						</button>
					)}

					{!isBlocked && isFriend && (
						<>
							<button
								onClick={() => setPendingAction('removeFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-red-50 text-red-600 hover:bg-red-100 transition"
							>
								Xóa bạn bè
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Chặn người này
							</button>
						</>
					)}

					{!isBlocked && hasPendingRequest && !isFriend && (
						<>
							<button
								onClick={() => setPendingAction('acceptFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-green-50 text-green-700 hover:bg-green-100 transition"
							>
								Chấp nhận yêu cầu kết bạn
							</button>
							<button
								onClick={() => setPendingAction('declineFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-red-50 text-red-600 hover:bg-red-100 transition"
							>
								Từ chối yêu cầu kết bạn
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Chặn người này
							</button>
						</>
					)}

					{!isBlocked && hasSentRequest && !isFriend && (
						<>
							<button
								onClick={() => setPendingAction('cancelRequest')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-yellow-50 text-yellow-700 hover:bg-yellow-100 transition"
							>
								Hủy yêu cầu kết bạn
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Chặn người này
							</button>
						</>
					)}

					{!isBlocked && !isFriend && !hasPendingRequest && !hasSentRequest && (
						<>
							<button
								onClick={() => setPendingAction('addFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 transition"
							>
								Thêm bạn
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Chặn người này
							</button>
						</>
					)}
				</div>
			</div>

			{/* Confirmation modal */}
			{pendingAction && (
				<ConfirmationModal
					isOpen={true}
					onClose={() => setPendingAction(null)}
					onConfirm={handleConfirm}
					isLoading={isActing}
					variant={CONFIRM_CONFIG[pendingAction].variant}
					title={CONFIRM_CONFIG[pendingAction].title}
					description={CONFIRM_CONFIG[pendingAction].description}
					confirmText={CONFIRM_CONFIG[pendingAction].confirmText}
				/>
			)}
		</>
	);
}
