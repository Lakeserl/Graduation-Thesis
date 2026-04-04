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

	handle(payload: Omit<CallActionPayload, 'op'>) {
		switch (payload.t) {
			case 'CALL_END':
				break;
			case 'CALL_RECEIVE_OFFER':
				// Caller send offer to receiver, receiver receive offer and send answer back to caller,
				// both of them will send signal data to each other until the connection is established.
				const { callLogId: offerCallLogId, sdp } =
					payload.d as CallReceiveOfferAction;
				const offerCall = global.activeCallSessions.get(offerCallLogId);
				if (!offerCall) {
					console.warn(
						'No active call session to offer for callLogId',
						offerCallLogId
					);
					return;
				}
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
				if (!answerCall) {
					console.warn(
						'No active call session to answer for callLogId',
						answerCallLogId
					);
					return;
				}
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
}
