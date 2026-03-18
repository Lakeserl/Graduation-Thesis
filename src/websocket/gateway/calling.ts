import {
	CallAcceptedData,
	CallAnswerData,
	CallEndedData,
	CallIceCandidateData,
	CallIncomingData,
	CallOfferData,
	CallRejectedData,
	GatewayEvent,
} from '../protocol';
import { buildDispatch, emitToUser } from './utils';

/** Notify the receiver that someone is calling them. */
export function dispatchCallIncoming(
	receiverId: string,
	data: CallIncomingData
): void {
	emitToUser(receiverId, buildDispatch(GatewayEvent.CALL_INCOMING, data));
}

/** Notify the caller that the receiver accepted the call. */
export function dispatchCallAccepted(
	callerId: string,
	data: CallAcceptedData
): void {
	emitToUser(callerId, buildDispatch(GatewayEvent.CALL_ACCEPTED, data));
}

/** Notify the other party that the call was rejected / cancelled. */
export function dispatchCallRejected(
	targetUserId: string,
	data: CallRejectedData
): void {
	emitToUser(targetUserId, buildDispatch(GatewayEvent.CALL_REJECTED, data));
}

/** Notify the other party that the call has ended. */
export function dispatchCallEnded(
	targetUserId: string,
	data: CallEndedData
): void {
	emitToUser(targetUserId, buildDispatch(GatewayEvent.CALL_ENDED, data));
}

/** Forward a WebRTC SDP offer to the target user. */
export function dispatchCallOffer(
	targetUserId: string,
	data: CallOfferData
): void {
	emitToUser(targetUserId, buildDispatch(GatewayEvent.CALL_OFFER, data));
}

/** Forward a WebRTC SDP answer to the target user. */
export function dispatchCallAnswer(
	targetUserId: string,
	data: CallAnswerData
): void {
	emitToUser(targetUserId, buildDispatch(GatewayEvent.CALL_ANSWER, data));
}

/** Forward a WebRTC ICE candidate to the target user. */
export function dispatchCallIceCandidate(
	targetUserId: string,
	data: CallIceCandidateData
): void {
	emitToUser(
		targetUserId,
		buildDispatch(GatewayEvent.CALL_ICE_CANDIDATE, data)
	);
}
