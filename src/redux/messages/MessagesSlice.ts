import { createSlice, PayloadAction } from '@reduxjs/toolkit';
import { MessageType } from '../../../.prisma/generated';
import { CallMetadata } from '../../lib/utilities/FrontendUtils';

export type Message = {
	id: string;
	content: string | null;
	type: MessageType;
	createdAt: Date | string;
	sentByUser: boolean;
	metadata: string;
};

/**
 * Normalized per-conversation state.
 * `ids` preserves insertion order (oldest → newest).
 * `entities` gives O(1) lookup, update, and dedup by key.
 */
type ConversationMessages = {
	ids: string[];
	entities: Record<string, Message>;
	isLoading: boolean;
	hasMore: boolean;
	cursor: string | null;
};

/** Defaults applied whenever a new conversation slot is created. */
const CONVERSATION_DEFAULTS = {
	ids: [] as string[],
	entities: {} as Record<string, Message>,
	isLoading: false,
	hasMore: true,
	cursor: null,
} satisfies ConversationMessages;

type MessagesState = Record<string, ConversationMessages>;

/** Ensures a conversation slot exists for the given userId. */
function ensure(state: MessagesState, userId: string): ConversationMessages {
	if (!state[userId])
		state[userId] = { ...CONVERSATION_DEFAULTS, ids: [], entities: {} };
	return state[userId];
}

const messagesSlice = createSlice({
	name: 'messages',
	initialState: {} as MessagesState,
	reducers: {
		// Replace the full message list for a conversation
		setMessages: (
			state,
			action: PayloadAction<{ userId: string; messages: Message[] }>
		) => {
			const { userId, messages } = action.payload;
			const slot = ensure(state, userId);
			slot.ids = messages.map((m) => m.id);
			slot.entities = Object.fromEntries(messages.map((m) => [m.id, m]));
		},

		// Prepend older messages (pagination — loaded above the current list)
		appendMessages: (
			state,
			action: PayloadAction<{ userId: string; messages: Message[] }>
		) => {
			const { userId, messages } = action.payload;
			const slot = ensure(state, userId);
			const newIds: string[] = [];
			for (const m of messages) {
				if (!slot.entities[m.id]) {
					newIds.push(m.id);
					slot.entities[m.id] = m;
				}
			}
			slot.ids = [...newIds, ...slot.ids];
		},

		// Add or update a single message (real-time / WebSocket)
		// If the id already exists the message is merged in-place,
		// preserving its position in the list.
		addMessage: (
			state,
			action: PayloadAction<{ userId: string; message: Message }>
		) => {
			const { userId, message } = action.payload;
			const slot = ensure(state, userId);
			if (slot.entities[message.id]) {
				slot.entities[message.id] = {
					...slot.entities[message.id],
					...message,
				};
			} else {
				slot.ids.push(message.id);
				slot.entities[message.id] = message;
			}
		},

		// Patch specific fields on an existing message
		updateMessage: (
			state,
			action: PayloadAction<{
				userId: string;
				messageId: string;
				updates: Partial<Message>;
			}>
		) => {
			const { userId, messageId, updates } = action.payload;
			const slot = state[userId];
			if (slot?.entities[messageId]) {
				slot.entities[messageId] = { ...slot.entities[messageId], ...updates };
			}
		},

		// Remove a message
		deleteMessage: (
			state,
			action: PayloadAction<{ userId: string; messageId: string }>
		) => {
			const { userId, messageId } = action.payload;
			const slot = state[userId];
			if (!slot) return;
			slot.ids = slot.ids.filter((id) => id !== messageId);
			delete slot.entities[messageId];
		},

		setLoading: (
			state,
			action: PayloadAction<{ userId: string; isLoading: boolean }>
		) => {
			const slot = ensure(state, action.payload.userId);
			slot.isLoading = action.payload.isLoading;
		},

		setHasMore: (
			state,
			action: PayloadAction<{ userId: string; hasMore: boolean }>
		) => {
			const slot = ensure(state, action.payload.userId);
			slot.hasMore = action.payload.hasMore;
		},

		setCursor: (
			state,
			action: PayloadAction<{ userId: string; cursor: string | null }>
		) => {
			const slot = ensure(state, action.payload.userId);
			slot.cursor = action.payload.cursor;
		},

		// Update call metadata fields on a specific message (by userId + messageId).
		// Merges partial CallMetadata into the existing metadata JSON, preserving
		// all other properties (startedAt, endedAt, status).
		updateCallMessage: (
			state,
			action: PayloadAction<{
				userId: string;
				messageId: string;
				updates: Partial<CallMetadata>;
			}>
		) => {
			const { userId, messageId, updates } = action.payload;
			const slot = state[userId];
			if (!slot?.entities[messageId]) return;
			const message = slot.entities[messageId];
			let existing: Partial<CallMetadata> = {};
			try {
				if (message.metadata) existing = JSON.parse(message.metadata);
			} catch {
				// keep existing as empty if metadata is malformed
			}
			slot.entities[messageId] = {
				...message,
				metadata: JSON.stringify({ ...existing, ...updates }),
			};
		},

		clearMessages: (state, action: PayloadAction<string>) => {
			delete state[action.payload];
		},

		MessagesDispose: () => ({}),
	},
});

export const messagesActions = messagesSlice.actions;
export const messagesReducer = messagesSlice.reducer;
