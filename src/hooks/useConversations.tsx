'use client';

import { conversationsActions } from '@/redux/conversations/ConversationsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { usersActions } from '@/redux/users/UsersSlice';
import { useEffect, useRef } from 'react';

/**
 * * Hook to fetch and manage user conversations.
 * * Top-level: As this hook should be used only once and early in the app lifecycle.
 */
export function useConversations(userId: string) {
	const {
		setConversations,
		setLoading,
		setHasMore,
		setNextCursor,
		markInitialized,
	} = conversationsActions;
	const { setUsers } = usersActions;

	const dispatch = useAppDispatch();
	const { conversations, isLoading, hasMore, nextCursor } = useAppSelector(
		(state) => state.conversations
	);

	// Use ref to track if we've already fetched
	const hasFetchedRef = useRef(false);

	useEffect(() => {
		// Only fetch if:
		// 1. We have a userId
		// 2. We haven't fetched yet
		// 3. We're not currently loading
		// 4. We don't have conversations yet
		if (
			userId &&
			!hasFetchedRef.current &&
			!isLoading &&
			conversations.length === 0
		) {
			hasFetchedRef.current = true;

			const fetchConversations = async () => {
				dispatch(setLoading(true));
				try {
					const response = await fetch(`/api/messages`);
					const { data } = await response.json();

					// data.conversations also return user data for convenience
					dispatch(setConversations(data.conversations));
					dispatch(setUsers(data.conversations));
					dispatch(setHasMore(data.hasMore));
					dispatch(setNextCursor(data.nextCursor));
					dispatch(markInitialized());
				} catch (error) {
					console.error('Failed to fetch conversations:', error);
					// Reset on error so it can retry
					hasFetchedRef.current = false;
				} finally {
					dispatch(setLoading(false));
				}
			};

			fetchConversations();
		}
	}, [
		userId,
		isLoading,
		conversations.length,
		dispatch,
		setConversations,
		setLoading,
		setHasMore,
		setNextCursor,
		hasMore,
		nextCursor,
		markInitialized,
		setUsers,
	]);

	return { conversations, isLoading };
}
