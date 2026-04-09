import { HTTPStatusCode } from '@/lib/constants';
import {
	InternalServerErrorResponse,
	Response,
	SelfActionNotAllowedResponse,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callLogService } from '@/services/callLog.service';
import { dispatchCallRejected } from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';

interface RouteParams {
	userId: string;
}

interface RequestBody {
	callId: string;
}

export async function POST(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: receiverId } = await params;
		if (receiverId === user.id) return SelfActionNotAllowedResponse();

		const { callId } = (await request.json()) as RequestBody;

		const userInCallId = global.usersInCall.get(user.id);
		// Check if has no active call
		if (!userInCallId)
			return Response(
				{ message: 'No active call found to reject.' },
				HTTPStatusCode.BAD_REQUEST
			);
		if (userInCallId !== callId) {
			return Response(
				{ message: 'Invalid call ID.' },
				HTTPStatusCode.BAD_REQUEST
			);
		}

		const callManager = global.activeCallSessions.get(callId);
		if (!callManager)
			return Response(
				{ message: 'Call session not found.' },
				HTTPStatusCode.BAD_REQUEST
			);

		// Change call state for message log to "CANCELLED"
		await callLogService.updateCallStatus(callId, 'CANCELLED');

		// Remove from active sessions and mark users as not in call
		global.activeCallSessions.get(callId)?.dispose();

		// Notify receiver via WebSocket
		dispatchCallRejected(receiverId, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
			reason: 'cancelled',
		});
		dispatchCallRejected(user.id, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
			reason: 'cancelled',
		});
		// todo: receive this event in caller client and show "Call cancelled" notification, also update the call log message status to "Cancelled" in real-time

		return Response({
			message: 'Call cancelled.',
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/cancel:', err);
		return InternalServerErrorResponse('Failed to cancel call.');
	}
}
