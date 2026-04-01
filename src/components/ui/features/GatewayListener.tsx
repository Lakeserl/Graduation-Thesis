'use client';

import { useSocketContext } from '@/components/context/SocketContext';
import { conversationsActions } from '@/redux/conversations/ConversationsSlice';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch } from '@/redux/hooks';
import { messagesActions } from '@/redux/messages/MessagesSlice';
import {
	GatewayEvent,
	GatewayOpcode,
	ServerToClientPayload,
} from '@/websocket/protocol';
import { useUser } from '@clerk/nextjs';
import { useEffect } from 'react';

/**
 * Headless component — renders nothing.
 *
 * Owns the single WebSocket connection for the authenticated session and fans
 * out every gateway DISPATCH event into the Redux store. Mount it once at the
 * top of the authenticated layout so the socket is alive for the whole session.
 */
export function GatewayListener() {
	const { user } = useUser();
	const dispatch = useAppDispatch();
	const { socket } = useSocketContext();

	const { updateConversation } = conversationsActions;
	const { addMessage } = messagesActions;
	const {
		addOrUpdateRequest,
		addFriends,
		removeSentRequest,
		removeRequest,
		removeFriend,
		setBeBlocked,
		removeBeBlocked,
	} = friendsActions;

	useEffect(() => {
		if (!socket) return;
		const handleGateway = (payload: ServerToClientPayload) => {
			if (payload.op !== GatewayOpcode.DISPATCH) return;

			switch (payload.t) {
				// ── New message received ────────────────────────────────────
				case GatewayEvent.MESSAGE_CREATE: {
					const {
						id,
						senderId,
						receiverId,
						content,
						type,
						createdAt,
						metadata,
					} = payload.d;

					// Determine perspective: am I the sender or the receiver?
					const isSentByMe = senderId === user?.id;
					// The conversation is keyed by the OTHER person's userId.
					const conversationPartnerId = isSentByMe ? receiverId : senderId;

					dispatch(
						addMessage({
							userId: conversationPartnerId,
							message: {
								id,
								content,
								type: type as Parameters<
									typeof addMessage
								>[0]['message']['type'],
								createdAt,
								sentByUser: isSentByMe,
								metadata: metadata,
							},
						})
					);

					dispatch(
						updateConversation({
							userId: conversationPartnerId,
							lastMessage: {
								id,
								content,
								type: type as Parameters<
									typeof addMessage
								>[0]['message']['type'],
								createdAt,
								sentByUser: isSentByMe,
								metadata: metadata,
							},
							updatedAt: createdAt,
						})
					);
					break;
				}

				// ── Incoming friend request ─────────────────────────────────
				case GatewayEvent.FRIEND_REQUEST_CREATE: {
					const { requestId, sender } = payload.d;
					dispatch(addOrUpdateRequest({ userId: sender.userId, requestId }));
					break;
				}

				// ── Our sent request was accepted ───────────────────────────
				case GatewayEvent.FRIEND_REQUEST_ACCEPT: {
					const { userId, friend } = payload.d;
					dispatch(removeSentRequest({ userId }));
					dispatch(addFriends([friend.userId]));
					break;
				}

				// ── Our sent request was rejected ───────────────────────────
				case GatewayEvent.FRIEND_REQUEST_REJECT: {
					const { userId } = payload.d;
					dispatch(removeSentRequest({ userId }));
					break;
				}

				// ── A pending request to us was cancelled ───────────────────
				case GatewayEvent.FRIEND_REQUEST_CANCEL: {
					const { userId } = payload.d;
					dispatch(removeRequest({ userId }));
					break;
				}

				// ── A friend removed us ─────────────────────────────────────
				case GatewayEvent.FRIEND_REMOVE: {
					const { userId } = payload.d;
					dispatch(removeFriend(userId));
					break;
				}

				// ── Someone blocked us ──────────────────────────────────────
				case GatewayEvent.FRIEND_BLOCK: {
					const { userId } = payload.d;
					// Mark the blocker in our be-blocked set and sever the
					// relationship from our side (they can no longer be a
					// friend or have a pending request with us).
					dispatch(setBeBlocked(userId));
					dispatch(removeFriend(userId));
					dispatch(removeRequest({ userId }));
					dispatch(removeSentRequest({ userId }));
					break;
				}

				// ── Someone unblocked us ────────────────────────────────────
				case GatewayEvent.FRIEND_UNBLOCK: {
					const { userId } = payload.d;
					dispatch(removeBeBlocked(userId));
					break;
				}
			}
		};

		socket.on('gateway', handleGateway);
		console.log('[GatewayListener] subscribed to gateway events');
		return () => {
			socket.off('gateway', handleGateway);
			console.log(
				'[GatewayListener] unsubscribed/disconnected from gateway events'
			);
		};
	}, [
		socket,
		user?.id,
		dispatch,
		addMessage,
		updateConversation,
		addOrUpdateRequest,
		addFriends,
		removeSentRequest,
		removeRequest,
		removeFriend,
		setBeBlocked,
		removeBeBlocked,
	]);

	return null;
}
