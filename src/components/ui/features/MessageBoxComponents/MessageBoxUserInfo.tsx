'use client';

import { ConfirmationModal } from '@/components/ui/atoms/ConfirmationModal';
import { AvatarFrame } from '@/components/ui/display/AvatarFrame';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { useState } from 'react';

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
	| 'blockUser';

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
		title: 'Send Friend Request',
		description: 'Send a friend request to this user?',
		confirmText: 'Send Request',
		variant: 'default',
	},
	cancelRequest: {
		title: 'Cancel Friend Request',
		description: 'Cancel the friend request you sent?',
		confirmText: 'Cancel Request',
		variant: 'danger',
	},
	acceptFriend: {
		title: 'Accept Friend Request',
		description: "Accept this user's friend request?",
		confirmText: 'Accept',
		variant: 'default',
	},
	declineFriend: {
		title: 'Decline Friend Request',
		description: "Decline this user's friend request?",
		confirmText: 'Decline',
		variant: 'danger',
	},
	removeFriend: {
		title: 'Remove Friend',
		description: 'Are you sure you want to remove this user from your friends?',
		confirmText: 'Remove',
		variant: 'danger',
	},
	blockUser: {
		title: 'Block User',
		description:
			"Are you sure you want to block this user? They won't be able to message you.",
		confirmText: 'Block',
		variant: 'danger',
	},
};

export function MessageBoxUserInfo({
	userId,
	onClose,
}: MessageBoxUserInfoProps) {
	const dispatch = useAppDispatch();
	const user = useAppSelector((state) => state.users.value[userId]);
	const { requests, sent, friends } = useAppSelector((state) => state.friends);

	const [pendingAction, setPendingAction] = useState<ConfirmAction | null>(
		null
	);
	const [isActing, setIsActing] = useState(false);

	if (!user) return null;

	const requestId = requests[userId];
	const sentRequestId = sent[userId];
	const isFriend = friends.includes(userId);
	const hasPendingRequest = !!requestId;
	const hasSentRequest = !!sentRequestId;

	const fullName = `${user.firstName} ${user.lastName}`.trim();

	const handleConfirm = async () => {
		if (!pendingAction || isActing) return;
		setIsActing(true);
		try {
			switch (pendingAction) {
				case 'addFriend': {
					const res = await fetch('/api/friends/request', {
						method: 'POST',
						headers: { 'Content-Type': 'application/json' },
						body: JSON.stringify({ receiverId: userId }),
					});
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
					const res = await fetch('/api/friends/cancel', {
						method: 'POST',
						headers: { 'Content-Type': 'application/json' },
						body: JSON.stringify({ requestId: sentRequestId }),
					});
					if (res.ok) {
						dispatch(friendsActions.removeSentRequest({ userId }));
					}
					break;
				}
				case 'acceptFriend': {
					if (!requestId) break;
					const res = await fetch('/api/friends/accept', {
						method: 'POST',
						headers: { 'Content-Type': 'application/json' },
						body: JSON.stringify({ requestId }),
					});
					if (res.ok) {
						dispatch(friendsActions.removeRequest({ userId }));
						dispatch(friendsActions.addFriends([userId]));
					}
					break;
				}
				case 'declineFriend': {
					if (!requestId) break;
					const res = await fetch('/api/friends/reject', {
						method: 'POST',
						headers: { 'Content-Type': 'application/json' },
						body: JSON.stringify({ requestId }),
					});
					if (res.ok) {
						dispatch(friendsActions.removeRequest({ userId }));
					}
					break;
				}
				case 'removeFriend': {
					const res = await fetch('/api/friends/remove', {
						method: 'POST',
						headers: { 'Content-Type': 'application/json' },
						body: JSON.stringify({ receiverId: userId }),
					});
					if (res.ok) {
						dispatch(friendsActions.removeFriend(userId));
						onClose?.();
					}
					break;
				}
				case 'blockUser': {
					// TODO: implement /api/friends/block
					console.warn('Block user is not yet implemented.');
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
						<p className="text-xs text-gray-400 mt-1 italic">No bio yet</p>
					)}
				</div>

				{/* Action buttons */}
				<div className="flex flex-col gap-2 w-full pt-1">
					{isFriend && (
						<>
							<button
								onClick={() => setPendingAction('removeFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-red-50 text-red-600 hover:bg-red-100 transition"
							>
								Remove Friend
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Block User
							</button>
						</>
					)}

					{hasPendingRequest && !isFriend && (
						<>
							<button
								onClick={() => setPendingAction('acceptFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-green-50 text-green-700 hover:bg-green-100 transition"
							>
								Accept Friend Request
							</button>
							<button
								onClick={() => setPendingAction('declineFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-red-50 text-red-600 hover:bg-red-100 transition"
							>
								Decline Friend Request
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Block User
							</button>
						</>
					)}

					{hasSentRequest && !isFriend && (
						<>
							<button
								onClick={() => setPendingAction('cancelRequest')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-yellow-50 text-yellow-700 hover:bg-yellow-100 transition"
							>
								Cancel Friend Request
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Block User
							</button>
						</>
					)}

					{!isFriend && !hasPendingRequest && !hasSentRequest && (
						<>
							<button
								onClick={() => setPendingAction('addFriend')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-indigo-50 text-indigo-700 hover:bg-indigo-100 transition"
							>
								Add Friend
							</button>
							<button
								onClick={() => setPendingAction('blockUser')}
								className="w-full py-2 text-sm font-medium rounded-xl bg-gray-100 text-gray-600 hover:bg-gray-200 transition"
							>
								Block User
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
