import { createSlice, PayloadAction } from '@reduxjs/toolkit';

type FriendsState = {
	/**
	 * * Mapping of user IDs to their corresponding friend request IDs.
	 * * UserId -> RequestId
	 */
	requests: Record<string, string>;
	/**
	 * * List of user IDs that are friends with the current user.
	 * * This is separate from requests to allow for quick access to
	 * friend relationships without needing to check the requests object.
	 */
	friends: string[];
	isLoading: boolean;
	/**
	 * Indicates if the friends have been initialized/fetched at least once
	 */
	isInitialized: boolean;
};

const friendsSlice = createSlice({
	name: 'friends',
	initialState: {
		requests: {},
		friends: [],
		isLoading: false,
		isInitialized: false,
	} as FriendsState,
	reducers: {
		// Set the loading state when fetching friend requests
		setLoading: (state, action: PayloadAction<boolean>) => {
			state.isLoading = action.payload;
		},

		// Mark friends as initialized
		markInitialized: (state) => {
			state.isInitialized = true;
		},

		/**
		 * * Bulk add or update friend requests for multiple users for cache.
		 * * This can be used when fetching a list of friend requests from the server
		 * and needs to update the state with all of them at once. Each entry in the payload
		 */
		bulkAddOrUpdateRequests: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }[]>
		) => {
			action.payload.forEach(({ userId, requestId }) => {
				state.requests[userId] = requestId;
			});
		},

		/**
		 * * Add or Update a single friend request for a user for cache.
		 * * This can be used when receiving a new friend request
		 * or updating an existing one.
		 */
		addOrUpdateRequest: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }>
		) => {
			const { userId, requestId } = action.payload;
			state.requests[userId] = requestId;
		},

		/**
		 * Add friends as IDs for cache.
		 */
		addFriends: (state, action: PayloadAction<string[]>) => {
			const newFriends = action.payload.filter(
				(userId) => !state.friends.includes(userId)
			);
			state.friends.push(...newFriends);
		},

		/**
		 * * Remove a friend request for a specific user from cache.
		 * * This can be used when a friend request is accepted, declined, or canceled.
		 */
		removeRequest: (state, action: PayloadAction<{ userId: string }>) => {
			const { userId } = action.payload;
			delete state.requests[userId];
		},

		// Clear all friend requests (e.g., on logout)
		FriendsDispose: (state) => {
			state.requests = {};
			state.friends = [];
			state.isLoading = false;
			state.isInitialized = false;
		},
	},
});

export const friendsActions = friendsSlice.actions;
export const friendsReducer = friendsSlice.reducer;
