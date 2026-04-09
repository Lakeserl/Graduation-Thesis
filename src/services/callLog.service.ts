import { CallStatus } from '../../.prisma/generated';
import { BaseService } from './base.services';
import { messageService } from './message.service';

class CallLogService extends BaseService {
	get _() {
		return this.prisma.callLog;
	}

	/**
	 * Create a new call log and a CALL-type message linking to it.
	 * Returns both the callLog and the message.
	 */
	async initiateCall(callerId: string, receiverId: string) {
		const callLog = await this._.create({
			data: {
				callerId,
				receiverId,
				status: CallStatus.MISSED, // Default — updated when answered/completed
			},
			select: {
				id: true,
				status: true,
				startedAt: true,
			},
		});

		// Create a CALL-type message so it appears in the conversation
		const message = await messageService.createCallMessage({
			senderId: callerId,
			receiverId,
			callLogId: callLog.id,
		});

		return { callLog, message };
	}

	async updateCallStatus(callLogId: string, status: CallStatus) {
		return this._.update({
			where: { id: callLogId },
			data: { status },
		});
	}

	async endCall(callLogId: string, status: CallStatus) {
		return this._.update({
			where: { id: callLogId },
			data: {
				status,
				endedAt: new Date(),
			},
			select: {
				id: true,
				startedAt: true,
				endedAt: true,
			},
		});
	}

	async getCallLog(callLogId: string) {
		return this._.findUnique({
			where: { id: callLogId },
			select: {
				id: true,
				callerId: true,
				receiverId: true,
				status: true,
				startedAt: true,
				endedAt: true,
			},
		});
	}
}

export const callLogService = new CallLogService();
