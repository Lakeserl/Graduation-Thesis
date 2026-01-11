import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions } from '@/redux/users/UsersSlice';
import { useCallback, useEffect } from 'react';

/**
 * * Hook to fetch and cache a user by ID.
 * * Caches users in Redux store to avoid redundant fetches.
 */
export function useFetchUser(userId: string) {
	const dispatch = useAppDispatch();

	const { isInitialized: isConversationInitialized } = useAppSelector(
		(state) => state.conversations
	);

	const users = useAppSelector((state) => state.users.value);
	const user = users[userId];

	const fetchUser = useCallback(async () => {
		// Only fetch if conversation is initialized and user is not cached
		if (!isConversationInitialized || user) {
			return;
		}

		try {
			const response = await fetch(`/api/users/${userId}`);
			const { data } = await response.json();

			// Cache the user in Redux store
			dispatch(usersActions.setUser(data));
		} catch (error) {
			console.error('Error fetching user:', error);
		}
	}, [isConversationInitialized, user, userId, dispatch]);

	useEffect(() => {
		fetchUser();
	}, [fetchUser]);

	return {
		user,
		isLoading: !isConversationInitialized || !user,
		isInitialized: isConversationInitialized,
	};
}
