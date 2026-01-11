import { configureStore } from '@reduxjs/toolkit';
import { conversationsReducer } from './conversations/ConversationsSlice';
import { friendRequestsReducer } from './friendRequests/FriendRequestsSlice';
import { messagesReducer } from './messages/MessagesSlice';
import { usersReducer } from './users/UsersSlice';

export const makeStore = () => {
	return configureStore({
		reducer: {
			friendRequests: friendRequestsReducer,
			conversations: conversationsReducer,
			messages: messagesReducer,
			users: usersReducer,
		},
	});
};

// Infer the type of makeStore
export type AppStore = ReturnType<typeof makeStore>;
// Infer the `RootState` and `AppDispatch` types from the store itself
export type RootState = ReturnType<AppStore['getState']>;
export type AppDispatch = AppStore['dispatch'];
