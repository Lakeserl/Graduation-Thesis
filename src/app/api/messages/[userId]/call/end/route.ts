import {
	BadRequestResponse,
	InternalServerErrorResponse,
	NoPermissionResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callService } from '@/services/call.service';
import { dispatchCallEnded } from '@/websocket/gateway';
import { currentUser } from '@clerk/nextjs/server';
import { CallStatus } from '../../../../../../../.prisma/generated';

interface RouteParams {
	userId: string;
}

export async function POST(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: otherUserId } = await params;

		const body = await request.json().catch(() => null);
		const callLogId = body?.callLogId as string | undefined;
		if (!callLogId) return BadRequestResponse();

		const session = global.activeCallSessions?.get(callLogId);
		if (!session) return NoPermissionResponse();

		const isParticipant =
			session.callerId === user.id || session.receiverId === user.id;
		if (!isParticipant) return NoPermissionResponse();

		const callLog = await callService.endCall(callLogId, CallStatus.COMPLETED);

		// Clean up caches
		global.activeCallSessions?.delete(callLogId);
		global.usersInCall?.delete(session.callerId);
		global.usersInCall?.delete(session.receiverId);

		// Notify the other party
		dispatchCallEnded(otherUserId, {
			callLogId,
			userId: user.id,
			duration: callLog.duration,
		});

		return Response({
			callLogId,
			duration: callLog.duration,
		});
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/end:', err);
		return InternalServerErrorResponse('Failed to end call.');
	}
}
