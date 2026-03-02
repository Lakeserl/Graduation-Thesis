'use client';

import { ConfirmationModal } from '@/components/ui/atoms/ConfirmationModal';
import { unblockUser } from '@/lib/api';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { useState } from 'react';

interface MessageBoxRestrictionBannerProps {
	/** The ID of the other user in this conversation. */
	userId: string;
}

/**
 * Renders a contextual banner at the bottom of the message box when a block
 * restriction is in effect between the current user and the other participant.
 *
 * - **BLOCKED**: current user blocked the other → shows an explanation and an
 *   Unblock button guarded by a confirmation modal.
 * - **BE_BLOCKED**: other user blocked the current user → shows a read-only
 *   notice.
 *
 * Returns `null` when there is no restriction.
 */
export function MessageBoxRestrictionBanner({
	userId,
}: MessageBoxRestrictionBannerProps) {
	const dispatch = useAppDispatch();

	const isBlocked = useAppSelector((state) => !!state.friends.blocked[userId]);
	const isBeBlocked = useAppSelector(
		(state) => !!state.friends.beBlocked[userId]
	);

	const [confirmOpen, setConfirmOpen] = useState(false);
	const [isUnblocking, setIsUnblocking] = useState(false);

	if (!isBlocked && !isBeBlocked) return null;

	const handleUnblockConfirm = async () => {
		setIsUnblocking(true);
		try {
			const res = await unblockUser(userId);
			if (res.ok) {
				dispatch(friendsActions.removeBlocked(userId));
			}
		} catch (err) {
			console.error('Failed to unblock user:', err);
		} finally {
			setIsUnblocking(false);
			setConfirmOpen(false);
		}
	};

	/* ── BLOCKED banner (self-block takes priority) ────────────────────────── */
	if (isBlocked) {
		return (
			<>
				<div className="shrink-0 flex flex-col sm:flex-row items-center justify-between gap-2 px-4 py-3 bg-red-50 border-t border-red-200">
					<p className="text-sm text-red-600 text-center sm:text-left">
						You have blocked this user. You must unblock them to send messages.
					</p>
					<button
						onClick={() => setConfirmOpen(true)}
						className="shrink-0 px-4 py-1.5 text-sm rounded-lg bg-red-500 text-white hover:bg-red-600 transition"
					>
						Unblock
					</button>
				</div>

				<ConfirmationModal
					isOpen={confirmOpen}
					onClose={() => setConfirmOpen(false)}
					title="Unblock User"
					description="Are you sure you want to unblock this user? They will be able to message you again."
					confirmText="Unblock"
					variant="danger"
					isLoading={isUnblocking}
					onConfirm={handleUnblockConfirm}
				/>
			</>
		);
	}

	/* ── BE_BLOCKED banner ─────────────────────────────────────────────────── */
	return (
		<div className="shrink-0 flex items-center justify-center gap-2 px-4 py-3 bg-gray-100 border-t border-gray-200 text-sm text-gray-500 select-none">
			<span>🚫</span>
			<span>You have been blocked by this user.</span>
		</div>
	);
}
