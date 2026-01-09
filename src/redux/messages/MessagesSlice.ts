import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { MessageType } from '../../../.prisma/generated';

type Message = {
	id: string;
	content: string | null;
	type: MessageType;
	createdAt: Date | string;
	sentByUser: boolean;
};

interface MessagesState {
	// Key: userId, Value: messages array with that user
	messagesByUser: Record<string, Message[]>;
	// Track loading state per user
	loadingByUser: Record<string, boolean>;
	// Track if there are more messages to load
	hasMoreByUser: Record<string, boolean>;
	// Store cursor for pagination
	cursorByUser: Record<string, string | null>;
}

const messagesSlice = createSlice({
	name: 'messages',
	initialState: {
		messagesByUser: {},
		loadingByUser: {},
		hasMoreByUser: {},
		cursorByUser: {},
	} as MessagesState,
	reducers: {
		// Set initial messages for a user (replaces existing)
		setMessages: (
			state,
			action: PayloadAction<{ userId: string; messages: Message[] }>
		) => {
			const { userId, messages } = action.payload;
			state.messagesByUser[userId] = messages;
		},

		// Append more messages (for pagination)
		appendMessages: (
			state,
			action: PayloadAction<{ userId: string; messages: Message[] }>
		) => {
			const { userId, messages } = action.payload;
			if (!state.messagesByUser[userId]) {
				state.messagesByUser[userId] = [];
			}
			// Append older messages to the beginning
			state.messagesByUser[userId] = [
				...messages,
				...state.messagesByUser[userId],
			];
		},

		// Add a single new message (for real-time updates)
		addMessage: (
			state,
			action: PayloadAction<{ userId: string; message: Message }>
		) => {
			const { userId, message } = action.payload;
			if (!state.messagesByUser[userId]) {
				state.messagesByUser[userId] = [];
			}
			// Add new message to the end
			state.messagesByUser[userId].push(message);
		},

		// Update a specific message (e.g., delivery status)
		updateMessage: (
			state,
			action: PayloadAction<{
				userId: string;
				messageId: string;
				updates: Partial<Message>;
			}>
		) => {
			const { userId, messageId, updates } = action.payload;
			const messages = state.messagesByUser[userId];
			if (messages) {
				const index = messages.findIndex((m) => m.id === messageId);
				if (index !== -1) {
					messages[index] = { ...messages[index], ...updates };
				}
			}
		},

		// Delete a message
		deleteMessage: (
			state,
			action: PayloadAction<{ userId: string; messageId: string }>
		) => {
			const { userId, messageId } = action.payload;
			const messages = state.messagesByUser[userId];
			if (messages) {
				state.messagesByUser[userId] = messages.filter(
					(m) => m.id !== messageId
				);
			}
		},

		// Set loading state for a user
		setLoading: (
			state,
			action: PayloadAction<{ userId: string; isLoading: boolean }>
		) => {
			const { userId, isLoading } = action.payload;
			state.loadingByUser[userId] = isLoading;
		},

		// Set hasMore flag for pagination
		setHasMore: (
			state,
			action: PayloadAction<{ userId: string; hasMore: boolean }>
		) => {
			const { userId, hasMore } = action.payload;
			state.hasMoreByUser[userId] = hasMore;
		},

		// Set cursor for pagination
		setCursor: (
			state,
			action: PayloadAction<{ userId: string; cursor: string | null }>
		) => {
			const { userId, cursor } = action.payload;
			state.cursorByUser[userId] = cursor;
		},

		// Clear messages for a specific user
		clearMessages: (state, action: PayloadAction<string>) => {
			const userId = action.payload;
			delete state.messagesByUser[userId];
			delete state.loadingByUser[userId];
			delete state.hasMoreByUser[userId];
			delete state.cursorByUser[userId];
		},

		// Dispose/Clear all messages (e.g., on logout)
		MessagesDispose: (state) => {
			state.messagesByUser = {};
			state.loadingByUser = {};
			state.hasMoreByUser = {};
			state.cursorByUser = {};
		},
	},
});

export const messagesActions = messagesSlice.actions;
export const messagesReducer = messagesSlice.reducer;
