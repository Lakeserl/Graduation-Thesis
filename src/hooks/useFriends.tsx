'use client';

import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions } from '@/redux/users/UsersSlice';
import { useEffect, useRef } from 'react';

/**
 * * Hook to fetch user friends and friend requests.
 * * Top-level: As this hook should be used only once and early in the app lifecycle.
 */
export function useFriends(userId: string) {
	const {
		setLoading,
		markInitialized,
		bulkAddOrUpdateRequests,
		addFriends,
		bulkAddOrUpdateSentRequests,
	} = friendsActions;
	const { setUsers } = usersActions;

	const dispatch = useAppDispatch();
	const { requests, friends, sent } = useAppSelector((state) => state.friends);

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
			Object.keys(requests).length === 0 &&
			Object.keys(friends).length === 0
		) {
			hasFetchedRef.current = true;

			const fetchFriendRequests = async () => {
				dispatch(setLoading(true));
				try {
					const [requests, friends, sent] = await Promise.all([
						fetch(`/api/friends/requests`),
						fetch(`/api/friends`),
						fetch(`/api/friends/requests/sent`),
					]);
					const [
						{ data: requestsData },
						{ data: friendsData },
						{ data: sentData },
					] = await Promise.all([requests.json(), friends.json(), sent.json()]);

					dispatch(setUsers(requestsData.requests));
					dispatch(setUsers(friendsData.friends));
					dispatch(setUsers(sentData.sent));

					dispatch(bulkAddOrUpdateRequests(requestsData.requests));
					dispatch(
						addFriends(
							friendsData.friends.map((x: { userId: string }) => x.userId)
						)
					);
					dispatch(
						bulkAddOrUpdateSentRequests(
							sentData.sent.map((x: { userId: string; requestId: string }) => ({
								userId: x.userId,
								requestId: x.requestId,
							}))
						)
					);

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
		friends,
		setLoading,
		markInitialized,
		setUsers,
		bulkAddOrUpdateRequests,
		addFriends,
		bulkAddOrUpdateSentRequests,
		dispatch,
	]);

	return { requests, friends, sent };
}
