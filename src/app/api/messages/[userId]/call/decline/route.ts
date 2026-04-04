import { HTTPStatusCode } from '@/lib/constants';
import {
	InternalServerErrorResponse,
	InvalidTypeResponse,
	penaltyDurationKey,
	RequiredResponse,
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
	penaltyDuration?: number; // in minutes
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

		const { callId, penaltyDuration: _penaltyDuration } =
			(await request.json()) as RequestBody;
		let penaltyDuration = _penaltyDuration;
		if (!callId) return RequiredResponse('callId');
		if (typeof penaltyDuration !== 'undefined' && isNaN(penaltyDuration))
			return InvalidTypeResponse('penaltyDuration', 'number');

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

		// Change call state for message log to "DECLINED"
		await callLogService.updateCallStatus(callId, 'DECLINED');
		if (penaltyDuration) {
			penaltyDuration = Math.max(1, Math.min(penaltyDuration, 60)); // Clamp between 1 and 60 minutes
			const cooldownKey = penaltyDurationKey(callerId, user.id);
			const cooldownExpiry = Date.now() + penaltyDuration * 60 * 1000;
			global.callCooldowns.set(cooldownKey, cooldownExpiry);
		}

		// Remove from active sessions and mark users as not in call
		global.activeCallSessions.get(callId)?.dispose();

		// Notify caller via WebSocket
		dispatchCallRejected(callerId, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
			reason: 'declined',
		});
		dispatchCallRejected(user.id, {
			callLogId: callManager.callId,
			messageId: callManager.messageId,
			reason: 'declined',
		});
		// todo: receive this event in caller client and show "Call declined" notification, also update the call log message status to "Declined" in real-time

		return Response({
			message: 'Call declined.',
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/decline:', err);
		return InternalServerErrorResponse('Failed to decline call.');
	}
}
