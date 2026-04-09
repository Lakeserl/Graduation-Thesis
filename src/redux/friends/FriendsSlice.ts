import { createSlice, PayloadAction } from '@reduxjs/toolkit';

type FriendsState = {
	/**
	 * * Mapping of user IDs to their corresponding friend request IDs.
	 * * UserId -> RequestId
	 */
	requests: Record<string, string>;
	/**
	 * * Mapping of user IDs to their corresponding sent friend request IDs.
	 * * This is separate from incoming requests to allow for quick access to
	 * sent friend requests without needing to check the incoming requests object.
	 * * UserId -> RequestId
	 */
	sent: Record<string, string>;
	/**
	 * * Set of user IDs that are friends with the current user, stored as a
	 * * Record for O(1) lookup. UserId -> true
	 */
	friends: Record<string, true>;
	/**
	 * * Set of user IDs that the current user has blocked. UserId -> true
	 */
	blocked: Record<string, true>;
	/**
	 * * Set of user IDs that have blocked the current user. UserId -> true
	 */
	beBlocked: Record<string, true>;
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
		sent: {},
		friends: {},
		blocked: {},
		beBlocked: {},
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
			action.payload.forEach((userId) => {
				state.friends[userId] = true;
			});
		},

		/**
		 * * Bulk add or update sent friend requests for multiple users for cache.
		 * * This can be used when fetching a list of sent friend requests from the server
		 * and needs to update the state with all of them at once. Each entry in the payload
		 */
		bulkAddOrUpdateSentRequests: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }[]>
		) => {
			action.payload.forEach(({ userId, requestId }) => {
				state.sent[userId] = requestId;
			});
		},

		/**
		 * * Add or Update a single sent friend request for a user for cache.
		 * * This can be used when sending a new friend request
		 * or updating an existing one.
		 */
		addOrUpdateSentRequest: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }>
		) => {
			const { userId, requestId } = action.payload;
			state.sent[userId] = requestId;
		},

		/**
		 * * Remove a friend request for a specific user from cache.
		 * * This can be used when a friend request is accepted, declined, or canceled.
		 */
		removeRequest: (state, action: PayloadAction<{ userId: string }>) => {
			const { userId } = action.payload;
			delete state.requests[userId];
		},

		/**
		 * * Remove a user from the friends list for cache.
		 * * This can be used when a friendship is removed.
		 */
		removeFriend: (state, action: PayloadAction<string>) => {
			delete state.friends[action.payload];
		},

		/**
		 * * Remove a sent friend request for a specific user from cache.
		 * * This can be used when a sent friend request is accepted, declined, or canceled.
		 */
		removeSentRequest: (state, action: PayloadAction<{ userId: string }>) => {
			const { userId } = action.payload;
			delete state.sent[userId];
		},

		/**
		 * * Mark a user as blocked by the current user.
		 */
		setBlocked: (state, action: PayloadAction<string>) => {
			state.blocked[action.payload] = true;
			// A blocked user cannot simultaneously be a friend / pending
			delete state.friends[action.payload];
			delete state.requests[action.payload];
			delete state.sent[action.payload];
		},

		/**
		 * * Remove the blocked status for a user (i.e. unblock them).
		 */
		removeBlocked: (state, action: PayloadAction<string>) => {
			delete state.blocked[action.payload];
		},

		/**
		 * * Mark that the current user has been blocked by another user.
		 */
		setBeBlocked: (state, action: PayloadAction<string>) => {
			state.beBlocked[action.payload] = true;
		},

		/**
		 * * Remove the be-blocked status (e.g. the other user unblocked us).
		 */
		removeBeBlocked: (state, action: PayloadAction<string>) => {
			delete state.beBlocked[action.payload];
		},

		// Clear all friend requests (e.g., on logout)
		FriendsDispose: (state) => {
			state.requests = {};
			state.sent = {};
			state.friends = {};
			state.blocked = {};
			state.beBlocked = {};
			state.isLoading = false;
			state.isInitialized = false;
		},
	},
});

export const friendsActions = friendsSlice.actions;
export const friendsReducer = friendsSlice.reducer;
