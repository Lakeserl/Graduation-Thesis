'use client';

import { useSocketContext } from '@/components/context/SocketContext';
import { conversationsActions } from '@/redux/conversations/ConversationsSlice';
import { friendsActions } from '@/redux/friends/FriendsSlice';
import { useAppDispatch, useAppStore } from '@/redux/hooks';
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
	const store = useAppStore();
	const {
		socket,
		incomingCall,
		outgoingCall,
		setIncomingCall,
		setOutgoingCall,
		setIsActingCall,
		onCallAccepted,
		onCalleeReceivedSignal,
		onCallerReceivedAnswer,
	} = useSocketContext();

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

					// Ensure the partner's user messages is cached or fetched once.
					if (!store.getState().messages[conversationPartnerId]) return;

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

				/**
				 * @info - This event is triggered for the callee
				 * * Showing about an incoming call by setting the
				 * incoming call state in the SocketContext.
				 */
				case GatewayEvent.CALL_INCOMING: {
					const props = payload.d;
					setIncomingCall(props);
					break;
				}

				/**
				 * @info - This event is triggered for the caller
				 * * After the callee accepts the call, we receive this event
				 * to confirm the call is accepted
				 * * Create a STUN/TURN session and emit to the server to let
				 * the callee start the WebRTC connection
				 */
				case GatewayEvent.CALL_ACCEPTED: {
					const { callLogId, messageId } = payload.d;
					setIsActingCall(true);
					// todo: update state of calling message in message redux.
					// todo: create STUN/TURN session and emit to server to let callee start WebRTC connection.
					onCallAccepted({ callLogId });
					break;
				}

				/**
				 * @info - This event will be trigger for caller.
				 * * Call rejected (either by us or the other party) - in either case we clear
				 * the incoming call state and update the calling message if applicable
				 * * This could be triggered by either party rejecting the call,
				 * so we don't assume the perspective and just clear the incoming call state.
				 */
				case GatewayEvent.CALL_REJECTED: {
					const { callLogId, messageId, reason } = payload.d;
					// todo: update state of calling message in message redux.
					if (incomingCall) setIncomingCall(null);
					if (outgoingCall) setOutgoingCall(null);
					setIsActingCall(false);
					break;
				}

				/**
				 * @info - This event will be triggered for callee.
				 * * When receiving a call offer from caller, we set the offer SDP in the incoming
				 * call state so the callee can create peer and send answer back to caller.
				 * * This is part of the WebRTC handshake process.
				 * * The caller will emit this event after creating the peer and generating the offer SDP.
				 */
				case GatewayEvent.CALL_OFFER: {
					const { callLogId, sdp } = payload.d;
					onCalleeReceivedSignal({ callLogId, sdp });
					break;
				}

				/**
				 * @info - This event will be triggered for caller.
				 * * When receiving a call answer from callee, we set the answer SDP in the outgoing
				 * call state so the caller can complete the peer connection and establish the call.
				 * * This is part of the WebRTC handshake process.
				 * * The callee will emit this event after creating the peer and generating the answer SDP.
				 */
				case GatewayEvent.CALL_ANSWER: {
					const { callLogId, sdp } = payload.d;
					onCallerReceivedAnswer({ callLogId, sdp });
					break;
				}

				default:
					console.warn(
						`[GatewayListener] unhandled gateway event type: ${payload.t}`
					);
					break;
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
		store,
		addMessage,
		updateConversation,
		addOrUpdateRequest,
		addFriends,
		removeSentRequest,
		removeRequest,
		removeFriend,
		setBeBlocked,
		removeBeBlocked,
		setIncomingCall,
		setOutgoingCall,
		incomingCall,
		outgoingCall,
		setIsActingCall,
		onCallAccepted,
		onCalleeReceivedSignal,
		onCallerReceivedAnswer,
	]);

	return null;
}
