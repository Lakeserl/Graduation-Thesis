import { HTTPStatusCode } from '@/lib/constants';
import {
	InternalServerErrorResponse,
	RequiredResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callLogService } from '@/services/callLog.service';
import { dispatchCallAccepted } from '@/websocket/gateway';
import { isSocketConnected } from '@/websocket/gateway/utils';
import { currentUser } from '@clerk/nextjs/server';

interface RouteParams {
	userId: string;
}

interface RequestBody {
	callId: string;
	socketId: string;
}

export async function POST(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: callerId } = await params;
		if (callerId === user.id) return SelfActionNotAllowedResponse();

		const { callId, socketId } = (await request.json()) as RequestBody;
		if (!callId) return RequiredResponse('callId');
		if (!socketId) return RequiredResponse('socketId');

		// Check if current user is connected to the gateway
		if (!isSocketConnected(socketId)) {
			return Response(
				{ message: 'You are currently unavailable, please reload the page.' },
				HTTPStatusCode.SERVICE_UNAVAILABLE
			);
		}

		const userInCallId = global.usersInCall.get(user.id);
		// Check if has no active call
		if (!userInCallId)
			return Response(
				{ message: 'No active call found to accept.' },
				HTTPStatusCode.BAD_REQUEST
			);
		// Check if caller is already in a call
		if (userInCallId !== callId) {
			return Response(
				{ message: 'You are currently in another call.' },
				HTTPStatusCode.CONFLICT
			);
		}

		const callManager = global.activeCallSessions.get(callId);
		if (!callManager)
			return Response(
				{ message: 'Call session not found.' },
				HTTPStatusCode.BAD_REQUEST
			);

		// Change call state for message log to "ANSWERED"
		await callLogService.updateCallStatus(callId, 'ANSWERED');

		// Notify caller via WebSocket
		dispatchCallAccepted(callerId, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
		});
		dispatchCallAccepted(user.id, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
		});
		// todo: receive this event in caller client and show "Call accepted" notification, also update the call log message status to "Answered" in real-time

		// Join the receiver to the call session, initialize the WebRTC connection, and start the call
		callManager.receiverJoin(socketId);

		return Response({
			message: 'Call accepted.',
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/accept:', err);
		return InternalServerErrorResponse('Failed to accept call.');
	}
}
