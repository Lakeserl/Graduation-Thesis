import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { MessageType } from '../../../.prisma/generated';

type Conversation = {
	userId: string;
	firstName: string;
	lastName: string;
	avatar: string | null;
	lastMessage: {
		id: string;
		content: string | null;
		type: MessageType;
		createdAt: Date;
		sentByUser: boolean;
	};
	updateAt: Date;
};

interface ConversationsState {
	conversations: Conversation[];
	isLoading: boolean;
}

const conversationsSlice = createSlice({
	name: 'conversations',
	initialState: {
		conversations: [],
		isLoading: false,
	} as ConversationsState,
	reducers: {
		setConversations: (state, action: PayloadAction<Conversation[]>) => {
			state.conversations = action.payload;
		},
		updateConversation: (state, action: PayloadAction<Conversation>) => {
			const index = state.conversations.findIndex(
				(c) => c.userId === action.payload.userId
			);
			if (index !== -1) {
				state.conversations[index] = action.payload;
			} else {
				state.conversations.unshift(action.payload);
			}
			// Re-sort by updateAt
			state.conversations.sort(
				(a, b) =>
					new Date(b.updateAt).getTime() - new Date(a.updateAt).getTime()
			);
		},
		setLoading: (state, action: PayloadAction<boolean>) => {
			state.isLoading = action.payload;
		},
	},
});

export const conversationsActions = conversationsSlice.actions;
export const conversationsReducer = conversationsSlice.reducer;
