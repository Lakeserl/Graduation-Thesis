import {
	BadRequestResponse,
	InternalServerErrorResponse,
	NoPermissionResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callService } from '@/services/call.service';
import { dispatchCallRejected } from '@/websocket/gateway';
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

		// Either participant can reject/cancel
		const isReceiver = session.receiverId === user.id;
		const isCaller = session.callerId === user.id;
		if (!isReceiver && !isCaller) return NoPermissionResponse();

		const reason = isCaller ? 'cancelled' : 'declined';
		const status = isCaller ? CallStatus.CANCELLED : CallStatus.DECLINED;

		await callService.updateCallStatus(callLogId, status);

		// Clean up caches
		global.activeCallSessions?.delete(callLogId);
		global.usersInCall?.delete(session.callerId);
		global.usersInCall?.delete(session.receiverId);

		// Notify the other party
		dispatchCallRejected(otherUserId, {
			callLogId,
			userId: user.id,
			reason,
		});

		return Response({ callLogId });
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/reject:', err);
		return InternalServerErrorResponse('Failed to reject call.');
	}
}
