'use client';

import { useAppDispatch, useAppSelector } from '@/redux/hooks';
import { messagesActions } from '@/redux/messages/MessagesSlice';
import { useCallback, useEffect, useRef } from 'react';
import { MessageType } from '../../.prisma/generated';

export function useMessages(userId: string, otherUserId: string) {
	const {
		setMessages,
		appendMessages,
		addMessage,
		setLoading,
		setHasMore,
		setCursor,
	} = messagesActions;

	const dispatch = useAppDispatch();
	const messages = useAppSelector(
		(state) => state.messages.messagesByUser[otherUserId] || []
	);
	const isLoading = useAppSelector(
		(state) => state.messages.loadingByUser[otherUserId] || false
	);
	const hasMore = useAppSelector(
		(state) => state.messages.hasMoreByUser[otherUserId] ?? true
	);
	const cursor = useAppSelector(
		(state) => state.messages.cursorByUser[otherUserId] || null
	);

	// Use ref to track which users we've already fetched (Set of userIds)
	const hasFetchedRef = useRef<Set<string>>(new Set());

	// Initial fetch
	useEffect(() => {
		if (
			userId &&
			otherUserId &&
			!hasFetchedRef.current.has(otherUserId) &&
			!isLoading &&
			messages.length === 0
		) {
			hasFetchedRef.current.add(otherUserId);

			const fetchMessages = async () => {
				dispatch(setLoading({ userId: otherUserId, isLoading: true }));
				try {
					const response = await fetch(`/api/messages/${otherUserId}?limit=50`);
					const { data } = await response.json();

					dispatch(
						setMessages({ userId: otherUserId, messages: data.messages })
					);
					dispatch(setHasMore({ userId: otherUserId, hasMore: data.hasMore }));
					dispatch(setCursor({ userId: otherUserId, cursor: data.nextCursor }));
				} catch (error) {
					console.error('Failed to fetch messages:', error);
					hasFetchedRef.current.delete(otherUserId);
				} finally {
					dispatch(setLoading({ userId: otherUserId, isLoading: false }));
				}
			};

			fetchMessages();
		}
	}, [
		userId,
		otherUserId,
		isLoading,
		messages.length,
		dispatch,
		setMessages,
		setLoading,
		setHasMore,
		setCursor,
	]);

	// Load more messages (pagination)
	const loadMore = useCallback(async () => {
		if (!hasMore || isLoading || !cursor) return;

		dispatch(setLoading({ userId: otherUserId, isLoading: true }));
		try {
			const response = await fetch(
				`/api/messages/${otherUserId}?limit=50&cursor=${cursor}`
			);
			const { data } = await response.json();

			dispatch(
				appendMessages({ userId: otherUserId, messages: data.messages })
			);
			dispatch(setHasMore({ userId: otherUserId, hasMore: data.hasMore }));
			dispatch(setCursor({ userId: otherUserId, cursor: data.nextCursor }));
		} catch (error) {
			console.error('Failed to load more messages:', error);
		} finally {
			dispatch(setLoading({ userId: otherUserId, isLoading: false }));
		}
	}, [
		hasMore,
		isLoading,
		cursor,
		otherUserId,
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
				const response = await fetch(`/api/messages/${otherUserId}`, {
					method: 'POST',
					headers: { 'Content-Type': 'application/json' },
					body: JSON.stringify({ content, type }),
				});

				const { data } = await response.json();

				// Add the new message to cache
				dispatch(
					addMessage({
						userId: otherUserId,
						message: {
							id: data.id,
							content: content,
							// eslint-disable-next-line @typescript-eslint/no-explicit-any
							type: type as any,
							createdAt: data.createdAt,
							sentByUser: true,
						},
					})
				);

				return data;
			} catch (error) {
				console.error('Failed to send message:', error);
				throw error;
			}
		},
		[otherUserId, dispatch, addMessage]
	);

	// Add received message from WebSocket
	const addReceivedMessage = useCallback(
		(message: {
			id: string;
			content: string | null;
			type: MessageType;
			createdAt: string | Date;
			senderId: string;
		}) => {
			// Only add if the message is from the other user in this conversation
			if (message.senderId === otherUserId) {
				dispatch(
					addMessage({
						userId: otherUserId,
						message: {
							id: message.id,
							content: message.content,
							type: message.type,
							createdAt: message.createdAt,
							sentByUser: false,
						},
					})
				);
			}
		},
		[otherUserId, dispatch, addMessage]
	);

	return {
		messages,
		isLoading,
		hasMore,
		loadMore,
		sendMessage,
		addReceivedMessage,
	};
}
