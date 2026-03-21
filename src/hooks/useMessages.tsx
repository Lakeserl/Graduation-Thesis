'use client';

import {
	getMessages,
	getRestriction,
	sendMessage as sendMessageApi,
} from '@/lib/api';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { messagesActions } from '@/redux/messages/MessagesSlice';
import { useCallback, useEffect, useRef } from 'react';
import { MessageType } from '../../.prisma/generated';

export function useMessages(receiverId: string) {
	const {
		setMessages,
		appendMessages,
		addMessage,
		setLoading,
		setHasMore,
		setCursor,
	} = messagesActions;

	const { setBlocked, setBeBlocked } = friendsActions;

	const dispatch = useAppDispatch();
	const messages = useAppSelector((state) => {
		const slot = state.messages[receiverId];
		if (!slot) return [];
		return slot.ids.map((id) => slot.entities[id]);
	});
	const isLoading = useAppSelector(
		(state) => state.messages[receiverId]?.isLoading ?? false
	);
	const hasMore = useAppSelector(
		(state) => state.messages[receiverId]?.hasMore ?? true
	);
	const cursor = useAppSelector(
		(state) => state.messages[receiverId]?.cursor ?? null
	);
	const isBlocked = useAppSelector(
		(state) => !!state.friends.blocked[receiverId]
	);
	const isBeBlocked = useAppSelector(
		(state) => !!state.friends.beBlocked[receiverId]
	);

	// Use ref to track which users we've already fetched (Set of userIds)
	const hasFetchedRef = useRef<Set<string>>(new Set());

	// Initial fetch
	useEffect(() => {
		if (
			receiverId &&
			!hasFetchedRef.current.has(receiverId) &&
			!isLoading &&
			messages.length === 0
		) {
			hasFetchedRef.current.add(receiverId);

			const fetchMessages = async () => {
				dispatch(setLoading({ userId: receiverId, isLoading: true }));
				try {
					const [{ data: messageData }, { data: restrictionData }] =
						await Promise.all([
							getMessages(receiverId, { limit: 50 }),
							getRestriction(receiverId),
						]);

					dispatch(
						setMessages({ userId: receiverId, messages: messageData.messages })
					);
					dispatch(
						setHasMore({ userId: receiverId, hasMore: messageData.hasMore })
					);
					dispatch(
						setCursor({ userId: receiverId, cursor: messageData.nextCursor })
					);

					// Cache block restriction
					if (restrictionData?.status === 'BLOCKED') {
						dispatch(setBlocked(receiverId));
					} else if (restrictionData?.status === 'BE_BLOCKED') {
						dispatch(setBeBlocked(receiverId));
					}
				} catch (error) {
					console.error('Failed to fetch messages:', error);
					hasFetchedRef.current.delete(receiverId);
				} finally {
					dispatch(setLoading({ userId: receiverId, isLoading: false }));
				}
			};

			fetchMessages();
		}
	}, [
		receiverId,
		isLoading,
		messages.length,
		dispatch,
		setMessages,
		setLoading,
		setHasMore,
		setCursor,
		setBlocked,
		setBeBlocked,
	]);

	// Load more messages (pagination)
	const loadMore = useCallback(async () => {
		if (!hasMore || isLoading || !cursor) return;

		dispatch(setLoading({ userId: receiverId, isLoading: true }));
		try {
			const { data } = await getMessages(receiverId, { limit: 50, cursor });

			dispatch(appendMessages({ userId: receiverId, messages: data.messages }));
			dispatch(setHasMore({ userId: receiverId, hasMore: data.hasMore }));
			dispatch(setCursor({ userId: receiverId, cursor: data.nextCursor }));
		} catch (error) {
			console.error(error);
		} finally {
			dispatch(setLoading({ userId: receiverId, isLoading: false }));
		}
	}, [
		hasMore,
		isLoading,
		cursor,
		receiverId,
		dispatch,
		appendMessages,
		setLoading,
		setHasMore,
		setCursor,
	]);

	// Send a new message
	const sendMessage = useCallback(
		async (content: string, type: string = 'TEXT') => {
			try {
				const res = await sendMessageApi(receiverId, content, type);
				const data = await res.json();

				if (!res.ok || !data?.message)
					throw new Error(data?.message || 'Failed to send message');

				// Add the new message to cache
				// dispatch(
				// 	addMessage({
				// 		userId: receiverId,
				// 		message: {
				// 			id: data.id,
				// 			content: content,
				// 			// eslint-disable-next-line @typescript-eslint/no-explicit-any
				// 			type: type as any,
				// 			createdAt: data.createdAt,
				// 			sentByUser: true,
				// 		},
				// 	})
				// );
				// Note: We rely on the WebSocket event to add the sent message to ensure

				return data;
			} catch (error) {
				console.error(error);
				throw error;
			}
		},
		// [receiverId, dispatch, addMessage]
		[receiverId]
	);

	// Add received message from WebSocket
	const addReceivedMessage = useCallback(
		(message: {
			id: string;
			content: string | null;
			type: MessageType;
			createdAt: string | Date;
			senderId: string;
			metadata: string;
		}) => {
			// Only add if the message is from the other user in this conversation
			if (message.senderId === receiverId) {
				dispatch(
					addMessage({
						userId: receiverId,
						message: {
							id: message.id,
							content: message.content,
							type: message.type,
							createdAt: message.createdAt,
							sentByUser: false,
							metadata: message.metadata,
						},
					})
				);
			}
		},
		[receiverId, dispatch, addMessage]
	);

	return {
		messages,
		isLoading,
		hasMore,
		isBlocked,
		isBeBlocked,
		loadMore,
		sendMessage,
		addReceivedMessage,
	};
}
