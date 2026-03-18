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

const COOLDOWN_DURATION = 5 * 60 * 1000; // 5 minutes

export async function POST(
	request: Request,
	{ params }: { params: Promise<RouteParams> }
) {
	try {
		const user = await currentUser();
		if (!user) return UnauthorizedResponse();

		const { userId: callerId } = await params;

		const body = await request.json().catch(() => null);
		const callLogId = body?.callLogId as string | undefined;
		if (!callLogId) return BadRequestResponse();

		const session = global.activeCallSessions?.get(callLogId);
		if (!session || session.receiverId !== user.id) {
			return NoPermissionResponse();
		}

		// Decline the call
		await callService.updateCallStatus(callLogId, CallStatus.DECLINED);

		// Clean up call session
		global.activeCallSessions?.delete(callLogId);
		global.usersInCall?.delete(session.callerId);
		global.usersInCall?.delete(session.receiverId);

		// Set cooldown: prevent this specific caller from calling again for 5 min
		const cooldownKey = `${callerId}:${user.id}`;
		global.callCooldowns?.set(cooldownKey, Date.now() + COOLDOWN_DURATION);

		// Auto-clear cooldown after duration
		setTimeout(() => {
			global.callCooldowns?.delete(cooldownKey);
		}, COOLDOWN_DURATION);

		// Notify caller
		dispatchCallRejected(callerId, {
			callLogId,
			userId: user.id,
			reason: 'cooldown',
		});

		return Response({ callLogId, cooldownSeconds: COOLDOWN_DURATION / 1000 });
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/cooldown:', err);
		return InternalServerErrorResponse('Failed to set call cooldown.');
	}
}
