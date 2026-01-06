import { createSlice, PayloadAction } from '@reduxjs/toolkit';

type FriendRequestsState = {
	userId: string;
};

const friendRequestsSlice = createSlice({
	name: 'friendRequests',
	initialState: [] as FriendRequestsState[],
	reducers: {
		set(state, action: PayloadAction<FriendRequestsState[]>) {
			state = action.payload;
		},
		push(state, action: PayloadAction<FriendRequestsState>) {
			state.push(action.payload);
		},
	},
});

export const friendRequestsActions = friendRequestsSlice.actions;
export const friendRequestsReducer = friendRequestsSlice.reducer;
