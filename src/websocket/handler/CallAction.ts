import {
	CallActionPayload,
	CallReceiveAnswerAction,
	CallReceiveOfferAction,
} from '@/websocket/protocol';
import { Server, Socket } from 'socket.io';
import baseSocket from '../baseSocket';
import { buildDispatch, emitToSocket } from '../gateway/utils';

export class CallActionSocket extends baseSocket {
	constructor(io: Server, socket: Socket) {
		super(io, socket);
	}

	async handle(payload: Omit<CallActionPayload, 'op'>) {
		switch (payload.t) {
			case 'CALL_END':
				// Either party can end the call, just clean up the session and broadcast to both parties.
				const { callLogId } = payload.d;
				const callSession = global.activeCallSessions.get(callLogId);
				// If caller or callee socket id is not the same, skip it
				if (
					!callSession ||
					(callSession.callerSocketId !== this.socket.id &&
						callSession.receiverSocketId !== this.socket.id)
				)
					return;

				if (!callSession.isEnding) await callSession.endCall();
				break;
			case 'CALL_RECEIVE_OFFER':
				// Caller send offer to receiver, receiver receive offer and send answer back to caller,
				// both of them will send signal data to each other until the connection is established.
				const { callLogId: offerCallLogId, sdp } =
					payload.d as CallReceiveOfferAction;
				const offerCall = global.activeCallSessions.get(offerCallLogId);
				// If caller socket id is not the same or no receiver socket id, skip it
				if (
					!offerCall ||
					offerCall.callerSocketId !== this.socket.id ||
					!offerCall.receiverSocketId
				)
					return;

				const receiverSocketId = offerCall.receiverSocketId;

				emitToSocket(
					receiverSocketId!,
					buildDispatch('CALL_OFFER', {
						callLogId: offerCallLogId,
						sdp,
					})
				);
				break;
			case 'CALL_RECEIVE_ANSWER':
				// Receiver send answer to caller, caller receive answer and complete the peer connection.
				const { callLogId: answerCallLogId, sdp: answerSdp } =
					payload.d as CallReceiveAnswerAction;
				const answerCall = global.activeCallSessions.get(answerCallLogId);
				// If receiver socket id is not the same or no caller socket id, skip it
				if (
					!answerCall ||
					answerCall.receiverSocketId !== this.socket.id ||
					!answerCall.callerSocketId
				)
					return;

				const callerSocketId = answerCall.callerSocketId;

				emitToSocket(
					callerSocketId!,
					buildDispatch('CALL_ANSWER', {
						callLogId: answerCallLogId,
						sdp: answerSdp,
					})
				);
				break;
			default:
				console.warn('Unknown CALL_ACTION for type', payload.t);
		}
	}

	async handleOnDisconnect() {
		// If the user is in an active call session, end the call and clean up the session.
		const userInCall = global.usersInCall.get(this.userId);
		if (!userInCall) return;

		const callSession = global.activeCallSessions.get(userInCall);
		if (
			callSession &&
			// Only end call if match specifies socket id
			(callSession.callerSocketId === this.socket.id ||
				callSession.receiverSocketId === this.socket.id) &&
			// Check if the current state is ending
			!callSession.isEnding
		) {
			await callSession.endCall();
		}
	}
}
