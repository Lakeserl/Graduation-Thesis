import { Socket } from 'socket.io';
import { buildDispatch } from '../gateway/utils';
import { GatewayEvent } from '../protocol';

/**
 * * This is a utility function to retrieve the current state of the WebSocket connection.
 * * Such as calling state, incoming call info, etc.
 */
const RetrieveCurrent = (socket: Socket) => {
	const userId = socket.data.userId;

	// If user is in call but not join yet, ring them.
	const isInCall = global.usersInCall.get(userId);
	if (isInCall) {
		const callSession = global.activeCallSessions.get(isInCall);
		if (callSession && !callSession.receiverSocketId) {
			// Delay the notification a bit to ensure the client has set up the event listener for CALL_INCOMING
			setTimeout(() => {
				// Recheck if the user is still in the same call session
				// and has not joined yet before emitting the notification
				// before emitting the event after 2 seconds
				if (
					global.activeCallSessions.get(isInCall)?.receiverSocketId ===
					undefined
				)
					socket.emit(
						'gateway',
						buildDispatch(GatewayEvent.CALL_INCOMING, {
							callLogId: callSession.callId,
							caller: callSession.callerData,
						})
					);
			}, 2000);
		}
	}
};

export default RetrieveCurrent;
