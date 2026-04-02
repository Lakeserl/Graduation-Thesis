'use client';

import { useBreakpoint } from '@/hooks/useBreakpoint';
import {
	acceptFriendRequest,
	cancelFriendRequest,
	rejectFriendRequest,
} from '@/lib/api/friends.api';
import { fullNameParser } from '@/lib/utilities';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { useEffect, useRef, useState } from 'react';
import { ConfirmationModal } from '../atoms/ConfirmationModal';
import { Modal } from '../atoms/Modal';
import { SearchInput } from '../atoms/SearchInput';
import { AvatarFrame } from '../display/AvatarFrame';
import { MessageUserInfo } from './MessageUserInfo';

// ─── Types ───────────────────────────────────────────────────────────────────

type RequestStatus = 'pending' | 'confirmed' | 'declined' | 'cancelled';
type ActiveTab = 'received' | 'sent';
type ActionType = 'confirm' | 'decline' | 'cancel';

interface SnapshotItem {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
	requestId: string;
	status: RequestStatus;
}

interface PendingAction {
	item: SnapshotItem;
	type: ActionType;
}

export interface FriendRequestsModalProps {
	isOpen: boolean;
	onClose: () => void;
}

// ─── Component ───────────────────────────────────────────────────────────────

export function FriendRequestsModal({
	isOpen,
	onClose,
}: FriendRequestsModalProps) {
	const dispatch = useAppDispatch();
	const { isMobile } = useBreakpoint();

	// Live Redux sources — kept in refs so the snapshot effect only runs on open
	const reduxRequests = useAppSelector((state) => state.friends.requests);
	const reduxSent = useAppSelector((state) => state.friends.sent);
	const users = useAppSelector((state) => state.users.value);
	const latestRequestsRef = useRef(reduxRequests);
	const latestSentRef = useRef(reduxSent);
	const latestUsersRef = useRef(users);
	latestRequestsRef.current = reduxRequests;
	latestSentRef.current = reduxSent;
	latestUsersRef.current = users;

	const [activeTab, setActiveTab] = useState<ActiveTab>('received');
	const [received, setReceived] = useState<SnapshotItem[]>([]);
	const [sent, setSent] = useState<SnapshotItem[]>([]);
	const [searchQuery, setSearchQuery] = useState('');

	const [pendingAction, setPendingAction] = useState<PendingAction | null>(
		null
	);
	const [isActioning, setIsActioning] = useState(false);
	const [selectedUserId, setSelectedUserId] = useState<string | null>(null);

	// Snapshot Redux state each time the modal opens — no live updates while open
	useEffect(() => {
		if (!isOpen) return;

		const buildItems = (record: Record<string, string>): SnapshotItem[] =>
			Object.entries(record).map(([userId, requestId]) => {
				const user = latestUsersRef.current[userId];
				return {
					userId,
					requestId,
					firstName: user?.firstName ?? '',
					lastName: user?.lastName ?? '',
					avatar: user?.avatar ?? null,
					status: 'pending',
				};
			});

		setReceived(buildItems(latestRequestsRef.current));
		setSent(buildItems(latestSentRef.current));
		setActiveTab('received');
		setSearchQuery('');
	}, [isOpen]);

	// ─── Search filter (shared across both tabs) ────────────────────────────────

	const lowerQuery = searchQuery.toLowerCase();
	const applyFilter = (list: SnapshotItem[]) =>
		lowerQuery
			? list.filter((item) =>
					`${item.firstName} ${item.lastName}`
						.toLowerCase()
						.includes(lowerQuery)
				)
			: list;

	const filteredReceived = applyFilter(received);
	const filteredSent = applyFilter(sent);
	const displayList =
		activeTab === 'received' ? filteredReceived : filteredSent;

	// ─── Pending counts (unfiltered, for tab badges) ────────────────────────────

	const pendingReceivedCount = received.filter(
		(i) => i.status === 'pending'
	).length;
	const pendingSentCount = sent.filter((i) => i.status === 'pending').length;

	// ─── Action handler ─────────────────────────────────────────────────────────

	const updateStatus = (
		tab: ActiveTab,
		userId: string,
		status: RequestStatus
	) => {
		const updater = (prev: SnapshotItem[]) =>
			prev.map((item) => (item.userId === userId ? { ...item, status } : item));
		if (tab === 'received') setReceived(updater);
		else setSent(updater);
	};

	const handleConfirmAction = async () => {
		if (!pendingAction) return;
		const { item, type } = pendingAction;
		setIsActioning(true);
		try {
			let res: globalThis.Response;
			if (type === 'confirm') {
				res = await acceptFriendRequest(item.requestId);
			} else if (type === 'decline') {
				res = await rejectFriendRequest(item.requestId);
			} else {
				res = await cancelFriendRequest(item.requestId);
			}

			if (res.ok) {
				if (type === 'confirm') {
					updateStatus('received', item.userId, 'confirmed');
					dispatch(friendsActions.removeRequest({ userId: item.userId }));
					dispatch(friendsActions.addFriends([item.userId]));
				} else if (type === 'decline') {
					updateStatus('received', item.userId, 'declined');
					dispatch(friendsActions.removeRequest({ userId: item.userId }));
				} else {
					updateStatus('sent', item.userId, 'cancelled');
					dispatch(friendsActions.removeSentRequest({ userId: item.userId }));
				}
			}
		} finally {
			setIsActioning(false);
			setPendingAction(null);
		}
	};

	// ─── Confirmation modal config ──────────────────────────────────────────────

	const confirmConfig = pendingAction
		? {
				title:
					pendingAction.type === 'confirm'
						? `Accept ${pendingAction.item.firstName}'s friend request?`
						: pendingAction.type === 'decline'
							? `Decline ${pendingAction.item.firstName}'s friend request?`
							: `Cancel your request to ${pendingAction.item.firstName}?`,
				confirmText:
					pendingAction.type === 'confirm'
						? 'Accept'
						: pendingAction.type === 'decline'
							? 'Decline'
							: 'Cancel Request',
				variant:
					pendingAction.type === 'confirm'
						? ('default' as const)
						: ('danger' as const),
			}
		: null;

	// ─── Render ────────────────────────────────────────────────────────────────

	return (
		<>
			<Modal
				isOpen={isOpen}
				onClose={onClose}
				showCloseButton
				className={`p-6 w-full max-w-md mx-4 flex flex-col ${isMobile ? 'h-[85vh]' : 'max-h-[85vh]'}`}
			>
				<h2 className="text-lg font-bold text-gray-900 mb-4 pr-6 shrink-0">
					Friend Requests
				</h2>

				{/* Tabs */}
				<div className="flex rounded-xl overflow-hidden border border-gray-200 mb-3 shrink-0">
					<button
						onClick={() => setActiveTab('received')}
						className={`flex-1 py-2 text-sm font-medium transition ${
							activeTab === 'received'
								? 'bg-indigo-600 text-white'
								: 'bg-white text-gray-600 hover:bg-gray-50'
						}`}
					>
						Received
						{pendingReceivedCount > 0 && (
							<span
								className={`ml-1.5 px-1.5 py-0.5 text-xs rounded-full ${
									activeTab === 'received'
										? 'bg-white/30 text-white'
										: 'bg-red-100 text-red-600'
								}`}
							>
								{pendingReceivedCount}
							</span>
						)}
					</button>
					<button
						onClick={() => setActiveTab('sent')}
						className={`flex-1 py-2 text-sm font-medium transition ${
							activeTab === 'sent'
								? 'bg-indigo-600 text-white'
								: 'bg-white text-gray-600 hover:bg-gray-50'
						}`}
					>
						Sent
						{pendingSentCount > 0 && (
							<span
								className={`ml-1.5 px-1.5 py-0.5 text-xs rounded-full ${
									activeTab === 'sent'
										? 'bg-white/30 text-white'
										: 'bg-gray-100 text-gray-600'
								}`}
							>
								{pendingSentCount}
							</span>
						)}
					</button>
				</div>

				{/* Search — shared filter across both tabs */}
				<SearchInput
					value={searchQuery}
					onChange={setSearchQuery}
					placeholder="Search by name…"
					className="mb-3 shrink-0"
				/>

				{/* List */}
				<div
					className="flex-1 overflow-y-auto custom-scrollbar min-h-0 space-y-2"
					style={isMobile ? undefined : { minHeight: '21rem' }}
				>
					{displayList.length === 0 ? (
						<div className="text-center py-10 text-gray-400 text-sm">
							{searchQuery
								? 'No results match your search'
								: activeTab === 'received'
									? 'No pending friend requests'
									: 'No sent friend requests'}
						</div>
					) : (
						displayList.map((item) => {
							const fullName =
								fullNameParser(item.firstName, item.lastName) || 'User';
							const isDone = item.status !== 'pending';

							return (
								<div
									key={item.userId}
									className="flex items-center gap-3 p-3 rounded-xl bg-gray-50"
								>
									{/* Clickable avatar */}
									<button
										type="button"
										onClick={() => setSelectedUserId(item.userId)}
										className="shrink-0 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
										title={`View ${fullName}'s profile`}
									>
										<AvatarFrame
											avatarUrl={item.avatar}
											username={fullName}
											frameWidth={10}
										/>
									</button>

									{/* Clickable name */}
									<div className="flex-1 min-w-0">
										<button
											type="button"
											onClick={() => setSelectedUserId(item.userId)}
											className="text-sm font-semibold text-gray-900 truncate hover:text-indigo-600 transition text-left w-full"
										>
											{fullName}
										</button>
									</div>

									{/* Action area */}
									{isDone ? (
										<span
											className={`text-xs font-medium px-2.5 py-1 rounded-full shrink-0 ${
												item.status === 'confirmed'
													? 'bg-green-100 text-green-700'
													: item.status === 'declined'
														? 'bg-red-100 text-red-600'
														: 'bg-gray-200 text-gray-500'
											}`}
										>
											{item.status === 'confirmed'
												? 'Confirmed'
												: item.status === 'declined'
													? 'Declined'
													: 'Cancelled'}
										</span>
									) : activeTab === 'received' ? (
										/* Confirm / Decline buttons */
										<div className="flex gap-2 shrink-0">
											<button
												onClick={() =>
													setPendingAction({ item, type: 'confirm' })
												}
												className="px-3 py-1 text-xs font-medium bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 transition"
											>
												Confirm
											</button>
											<button
												onClick={() =>
													setPendingAction({ item, type: 'decline' })
												}
												className="px-3 py-1 text-xs font-medium bg-gray-200 text-gray-700 rounded-lg hover:bg-gray-300 transition"
											>
												Decline
											</button>
										</div>
									) : (
										/* Cancel button for sent requests */
										<button
											onClick={() => setPendingAction({ item, type: 'cancel' })}
											className="px-3 py-1 text-xs font-medium bg-red-100 text-red-600 rounded-lg hover:bg-red-200 transition shrink-0"
										>
											Cancel
										</button>
									)}
								</div>
							);
						})
					)}
				</div>
			</Modal>

			{/* User info modal — sits above the main modal */}
			<Modal
				isOpen={selectedUserId !== null}
				onClose={() => setSelectedUserId(null)}
				showCloseButton
				className="w-full max-w-xs sm:max-w-sm mx-4"
			>
				{selectedUserId && (
					<MessageUserInfo
						userId={selectedUserId}
						onClose={() => setSelectedUserId(null)}
					/>
				)}
			</Modal>

			{/* Confirmation modal — sits above the main modal */}
			{pendingAction && confirmConfig && (
				<ConfirmationModal
					isOpen
					onClose={() => setPendingAction(null)}
					title={confirmConfig.title}
					confirmText={confirmConfig.confirmText}
					cancelText="Go back"
					variant={confirmConfig.variant}
					onConfirm={handleConfirmAction}
					isLoading={isActioning}
				/>
			)}
		</>
	);
}
