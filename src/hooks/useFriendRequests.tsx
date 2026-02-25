'use client';

import { friendRequestsActions } from '@/redux/friendRequests/FriendRequestsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions } from '@/redux/users/UsersSlice';
import { useEffect, useRef } from 'react';

/**
 * * Hook to fetch and manage user friend requests.
 * * Top-level: As this hook should be used only once and early in the app lifecycle.
 */
export function useFriendRequests(userId: string) {
	const { setLoading, markInitialized, bulkAddOrUpdateRequests } =
		friendRequestsActions;
	const { setUsers } = usersActions;

	const dispatch = useAppDispatch();
	const { requests } = useAppSelector((state) => state.friendRequests);

	// Use ref to track if we've already fetched
	const hasFetchedRef = useRef(false);

	useEffect(() => {
		// Only fetch if:
		// 1. We have a userId
		// 2. We haven't fetched yet
		// 3. We're not currently loading
		// 4. We don't have friend requests yet
		if (
			userId &&
			!hasFetchedRef.current &&
			Object.keys(requests).length === 0
		) {
			hasFetchedRef.current = true;

			const fetchFriendRequests = async () => {
				dispatch(setLoading(true));
				try {
					const response = await fetch(`/api/friends/requests`);
					const { data } = await response.json();

					// data.requests also return user data for convenience
					dispatch(bulkAddOrUpdateRequests(data.requests));
					dispatch(setUsers(data.requests));
					dispatch(markInitialized());
				} catch (error) {
					console.error('Failed to fetch friend requests:', error);
					// Reset on error so it can retry
					hasFetchedRef.current = false;
				} finally {
					dispatch(setLoading(false));
				}
			};

			fetchFriendRequests();
		}
	}, [
		userId,
		requests,
		setLoading,
		markInitialized,
		setUsers,
		bulkAddOrUpdateRequests,
		dispatch,
	]);

	return { requests };
}
