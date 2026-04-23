import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { MessageType } from '../../../.prisma/generated';
import { CallMetadata } from '../../lib/utilities/FrontendUtils';

export type Conversation = {
	userId: string;
	lastMessage: {
		id: string;
		content: string | null;
		type: MessageType;
		createdAt: string;
		sentByUser: boolean;
		metadata: string;
	} | null;
	updatedAt: string;
};

interface ConversationsState {
	conversations: Conversation[];
	isLoading: boolean;
	hasMore: boolean;
	nextCursor: string | null;
	/**
	 * Indicates if the conversations have been initialized/fetched at least once
	 */
	isInitialized: boolean;
}

/**
 * This will protect against unwanted fields in the conversation payload
 */
const conversationMapper = (payload: Conversation): Conversation => {
	return {
		userId: payload.userId,
		lastMessage: payload.lastMessage,
		updatedAt: payload.updatedAt,
	};
};

const conversationsSlice = createSlice({
	name: 'conversations',
	initialState: {
		conversations: [],
		isLoading: false,
		hasMore: false,
		nextCursor: null,
		isInitialized: false,
	} as ConversationsState,
	reducers: {
		// Set the entire conversations list
		setConversations: (state, action: PayloadAction<Conversation[]>) => {
			state.conversations = action.payload.map(conversationMapper);
		},
		// Update or add a conversation
		updateConversation: (state, action: PayloadAction<Conversation>) => {
			const index = state.conversations.findIndex(
				(c) => c.userId === action.payload.userId
			);
			if (index !== -1) {
				state.conversations[index] = conversationMapper(action.payload);
			} else {
				state.conversations.unshift(conversationMapper(action.payload));
			}
			// Re-sort by updatedAt
			state.conversations.sort(
				(a, b) =>
					new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime()
			);
		},

		// Set loading state
		setLoading: (state, action: PayloadAction<boolean>) => {
			state.isLoading = action.payload;
		},

		// Set hasMore flag
		setHasMore: (state, action: PayloadAction<boolean>) => {
			state.hasMore = action.payload;
		},

		// Set nextCursor for pagination
		setNextCursor: (state, action: PayloadAction<string | null>) => {
			state.nextCursor = action.payload;
		},

		// Mark conversations as initialized
		markInitialized: (state) => {
			state.isInitialized = true;
		},

		// Update call metadata fields on the last message of a conversation if the
		// message ID matches. Merges partial CallMetadata, preserving all properties
		// (startedAt, endedAt, status) that are not included in the update.
		updateCallLastMessage: (
			state,
			action: PayloadAction<{
				userId: string;
				messageId: string;
				updates: Partial<CallMetadata>;
			}>
		) => {
			const { userId, messageId, updates } = action.payload;
			const conversation = state.conversations.find((c) => c.userId === userId);
			if (
				!conversation?.lastMessage ||
				conversation.lastMessage.id !== messageId
			)
				return;
			let existing: Partial<CallMetadata> = {};
			try {
				if (conversation.lastMessage.metadata)
					existing = JSON.parse(conversation.lastMessage.metadata);
			} catch {
				// keep existing as empty if metadata is malformed
			}
			conversation.lastMessage = {
				...conversation.lastMessage,
				metadata: JSON.stringify({ ...existing, ...updates }),
			};
		},

		// Dispose/Clear all conversations (e.g., on logout)
		ConversationDispose: (state) => {
			state.conversations = [];
			state.isLoading = false;
			state.hasMore = false;
			state.nextCursor = null;
			state.isInitialized = false;
		},
	},
});

export const conversationsActions = conversationsSlice.actions;
export const conversationsReducer = conversationsSlice.reducer;
