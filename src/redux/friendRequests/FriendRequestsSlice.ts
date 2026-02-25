import { createSlice, PayloadAction } from '@reduxjs/toolkit';

// UserId -> RequestId
type FriendRequestsState = {
	requests: Record<string, string>;
	isLoading: boolean;
	/**
	 * Indicates if the conversations have been initialized/fetched at least once
	 */
	isInitialized: boolean;
};

const friendRequestsSlice = createSlice({
	name: 'friendRequests',
	initialState: {
		requests: {},
		isLoading: false,
		isInitialized: false,
	} as FriendRequestsState,
	reducers: {
		// Set the loading state when fetching friend requests
		setLoading: (state, action: PayloadAction<boolean>) => {
			state.isLoading = action.payload;
		},

		// Mark conversations as initialized
		markInitialized: (state) => {
			state.isInitialized = true;
		},

		// Set the friend requests (e.g., after fetching from API)
		bulkAddOrUpdateRequests: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }[]>
		) => {
			action.payload.forEach(({ userId, requestId }) => {
				state.requests[userId] = requestId;
			});
		},

		// Add or update a friend request for a user
		addOrUpdateRequest: (
			state,
			action: PayloadAction<{ userId: string; requestId: string }>
		) => {
			const { userId, requestId } = action.payload;
			state.requests[userId] = requestId;
		},

		// Remove a friend request for a user
		removeRequest: (state, action: PayloadAction<{ userId: string }>) => {
			const { userId } = action.payload;
			delete state.requests[userId];
		},

		// Clear all friend requests (e.g., on logout)
		FriendRequestDispose: (state) => {
			state.requests = {};
			state.isLoading = false;
			state.isInitialized = false;
		},
	},
});

export const friendRequestsActions = friendRequestsSlice.actions;
export const friendRequestsReducer = friendRequestsSlice.reducer;
