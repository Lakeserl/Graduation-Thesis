'use client';

import { useAuth } from '@clerk/nextjs';
import { useBreakpoint } from '@/hooks/useBreakpoint';
import { searchUsers } from '@/lib/api';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions, UserData } from '@/redux/users/UsersSlice';
import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { MessageSVG } from '../../svg/MessageSVG';
import { AvatarFrame } from '../display/AvatarFrame';
import { Modal } from '../atoms/Modal';
import { SearchInput } from '../atoms/SearchInput';
import { MessageUserInfo } from './MessageUserInfo';

// ─── Types ───────────────────────────────────────────────────────────────────

interface SearchedUser extends UserData {
	email?: string;
}

type ActiveTab = 'new' | 'friends';

export interface FindFriendsModalProps {
	isOpen: boolean;
	onClose: () => void;
}

// ─── Component ───────────────────────────────────────────────────────────────

export function FindFriendsModal({ isOpen, onClose }: FindFriendsModalProps) {
	const dispatch = useAppDispatch();
	const { userId: selfId } = useAuth();
	const { isMobile } = useBreakpoint();

	const reduxUsers = useAppSelector((state) => state.users.value);
	const reduxFriends = useAppSelector((state) => state.friends.friends);

	const [activeTab, setActiveTab] = useState<ActiveTab>('new');
	const [searchQuery, setSearchQuery] = useState('');

	// ── New Users state (fetched from API, includes non-friends) ───────────────
	const [newUsers, setNewUsers] = useState<SearchedUser[]>([]);
	const [isNewUsersFetching, setIsNewUsersFetching] = useState(false);

	// ── Selected user for profile info overlay ─────────────────────────────────
	const [selectedUserId, setSelectedUserId] = useState<string | null>(null);

	// Reset on open
	useEffect(() => {
		if (!isOpen) return;
		setActiveTab('new');
		setSearchQuery('');
		setNewUsers([]);
	}, [isOpen]);

	// Clear search when switching tabs
	const handleTabChange = (tab: ActiveTab) => {
		setActiveTab(tab);
		setSearchQuery('');
		if (tab === 'friends') setNewUsers([]);
	};

	// ── Debounced fetch for "New Users" tab ────────────────────────────────────
	const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
	const abortRef = useRef<AbortController | null>(null);

	useEffect(() => {
		if (activeTab !== 'new') return;

		// Clear previous timer
		if (debounceRef.current) clearTimeout(debounceRef.current);
		// Abort any in-flight request
		abortRef.current?.abort();

		const trimmed = searchQuery.trim();
		if (!trimmed) {
			setNewUsers([]);
			setIsNewUsersFetching(false);
			return;
		}

		setIsNewUsersFetching(true);

		debounceRef.current = setTimeout(async () => {
			const controller = new AbortController();
			abortRef.current = controller;

			try {
				const { data } = await searchUsers(trimmed);
				if (controller.signal.aborted) return;

				const users: SearchedUser[] = (data.users ?? []).filter(
					(u: SearchedUser) => u.userId !== selfId
				);
				// Cache user records (without email) in Redux
				dispatch(
					usersActions.setUsers(
						users.map(({ userId, firstName, lastName, avatar, bio }) => ({
							userId,
							firstName,
							lastName,
							avatar: avatar ?? null,
							bio: bio ?? null,
						}))
					)
				);
				setNewUsers(users);
			} catch (err: unknown) {
				if (err instanceof Error && err.name === 'AbortError') return;
				console.error('[FindFriendsModal] searchUsers error:', err);
			} finally {
				if (!controller.signal.aborted) setIsNewUsersFetching(false);
			}
		}, 700);

		return () => {
			if (debounceRef.current) clearTimeout(debounceRef.current);
		};
	}, [searchQuery, activeTab, selfId, dispatch]);

	// ── Friend cache filter (instant, no fetch) ────────────────────────────────
	const friendUserIds = Object.keys(reduxFriends);
	const lower = searchQuery.toLowerCase().trim();
	const filteredFriends: UserData[] = lower
		? friendUserIds
				.map((uid) => reduxUsers[uid])
				.filter(
					(u): u is UserData =>
						!!u && `${u.firstName} ${u.lastName}`.toLowerCase().includes(lower)
				)
		: friendUserIds
				.map((uid) => reduxUsers[uid])
				.filter((u): u is UserData => !!u);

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
					Tìm Bạn Bè
				</h2>

				{/* Tabs */}
				<div className="flex rounded-xl overflow-hidden border border-gray-200 mb-3 shrink-0">
					<button
						onClick={() => handleTabChange('new')}
						className={`flex-1 py-2 text-sm font-medium transition ${
							activeTab === 'new'
								? 'bg-indigo-600 text-white'
								: 'bg-white text-gray-600 hover:bg-gray-50'
						}`}
					>
						Người dùng mới
					</button>
					<button
						onClick={() => handleTabChange('friends')}
						className={`flex-1 py-2 text-sm font-medium transition ${
							activeTab === 'friends'
								? 'bg-indigo-600 text-white'
								: 'bg-white text-gray-600 hover:bg-gray-50'
						}`}
					>
						Bạn bè
						{friendUserIds.length > 0 && (
							<span
								className={`ml-1.5 px-1.5 py-0.5 text-xs rounded-full ${
									activeTab === 'friends'
										? 'bg-white/30 text-white'
										: 'bg-gray-100 text-gray-600'
								}`}
							>
								{friendUserIds.length}
							</span>
						)}
					</button>
				</div>

				{/* Search — placeholder changes per tab */}
				<SearchInput
					value={searchQuery}
					onChange={setSearchQuery}
					placeholder={
						activeTab === 'new'
							? 'Tìm kiếm theo tên hoặc email…'
							: 'Tìm bạn bè theo tên…'
					}
					className="mb-3 shrink-0"
				/>

				{/* List */}
				<div
					className="flex-1 overflow-y-auto custom-scrollbar min-h-0 space-y-1.5"
					style={isMobile ? undefined : { minHeight: '21rem' }}
				>
					{activeTab === 'new' ? (
						<>
							{!searchQuery.trim() ? (
								<div className="text-center py-10 text-gray-400 text-sm">
									Nhập tên hoặc email để tìm người mới
								</div>
							) : isNewUsersFetching && newUsers.length === 0 ? (
								<div className="text-center py-10 text-gray-400 text-sm animate-pulse">
									Đang tìm kiếm…
								</div>
							) : newUsers.length === 0 ? (
								<div className="text-center py-10 text-gray-400 text-sm">
									Không tìm thấy người dùng
								</div>
							) : (
								<>
									{isNewUsersFetching && (
										<p className="text-xs text-center text-gray-400 animate-pulse mb-1">
											Updating…
										</p>
									)}
									{newUsers.map((user) => (
										<UserRow
											key={user.userId}
											userId={user.userId}
											firstName={user.firstName}
											lastName={user.lastName}
											avatar={user.avatar ?? null}
											subtitle={user.email}
											onAvatarClick={() => setSelectedUserId(user.userId)}
											onNameClick={() => setSelectedUserId(user.userId)}
										/>
									))}
								</>
							)}
						</>
					) : (
						<>
							{filteredFriends.length === 0 ? (
								<div className="text-center py-10 text-gray-400 text-sm">
									{lower
										? 'Không có bạn bè nào khớp với tìm kiếm'
										: 'Chưa có bạn bè'}
								</div>
							) : (
								filteredFriends.map((user) => (
									<UserRow
										key={user.userId}
										userId={user.userId}
										firstName={user.firstName}
										lastName={user.lastName}
										avatar={user.avatar ?? null}
										onAvatarClick={() => setSelectedUserId(user.userId)}
										onNameClick={() => setSelectedUserId(user.userId)}
									/>
								))
							)}
						</>
					)}
				</div>
			</Modal>

			{/* User info overlay */}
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
		</>
	);
}

// ─── UserRow sub-component ────────────────────────────────────────────────────

interface UserRowProps {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
	subtitle?: string;
	onAvatarClick: () => void;
	onNameClick: () => void;
}

function UserRow({
	userId,
	firstName,
	lastName,
	avatar,
	subtitle,
	onAvatarClick,
	onNameClick,
}: UserRowProps) {
	const name = `${firstName} ${lastName}`.trim() || 'User';

	return (
		<div className="flex items-center gap-3 p-3 rounded-xl bg-gray-50 hover:bg-gray-100 transition">
			{/* Avatar */}
			<button
				type="button"
				onClick={onAvatarClick}
				className="shrink-0 rounded-full focus:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500"
				title={`View ${name}'s profile`}
			>
				<AvatarFrame avatarUrl={avatar} username={name} frameWidth={10} />
			</button>

			{/* Name + subtitle */}
			<div className="flex-1 min-w-0">
				<button
					type="button"
					onClick={onNameClick}
					className="text-sm font-semibold text-gray-900 truncate hover:text-indigo-600 transition text-left w-full"
				>
					{name}
				</button>
				{subtitle && (
					<p className="text-xs text-gray-400 truncate">{subtitle}</p>
				)}
			</div>

			{/* Message button */}
			<Link
				href={`/messages/${userId}`}
				title="Send message"
				className="shrink-0 p-2 rounded-full text-indigo-500 hover:bg-indigo-100 transition"
			>
				<MessageSVG className="w-4 h-4" />
			</Link>
		</div>
	);
}
