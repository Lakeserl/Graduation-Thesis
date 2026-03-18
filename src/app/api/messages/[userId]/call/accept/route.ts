import {
	BadRequestResponse,
	InternalServerErrorResponse,
	NoPermissionResponse,
	Response,
	UnauthorizedResponse,
} from '@/lib/utilities';
import { callService } from '@/services/call.service';
import { dispatchCallAccepted } from '@/websocket/gateway';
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

		const { userId: callerId } = await params;

		const body = await request.json().catch(() => null);
		const callLogId = body?.callLogId as string | undefined;
		if (!callLogId) return BadRequestResponse();

		// Verify call session exists and this user is the receiver
		const session = global.activeCallSessions?.get(callLogId);
		if (
			!session ||
			session.receiverId !== user.id ||
			session.callerId !== callerId
		) {
			return NoPermissionResponse();
		}

		// Update call status to ANSWERED
		await callService.updateCallStatus(callLogId, CallStatus.ANSWERED);

		// Notify the caller
		dispatchCallAccepted(callerId, {
			callLogId,
			userId: user.id,
		});

		return Response({ callLogId });
	} catch (err) {
		console.error('Error in POST /api/messages/[userId]/call/accept:', err);
		return InternalServerErrorResponse('Failed to accept call.');
	}
}
