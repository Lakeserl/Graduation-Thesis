import { dispatchCallRejected } from '../gateway';

export interface CallManagerOptions {
	messageId: string;
	callId: string;
	callerData: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
	callerSocketId: string;
	receiverId: string;
}

class CallManager {
	/**
	 * Message Id of the call log message associated with this call session, used for updating the message status (e.g. ringing, accepted, rejected) in real-time via WebSocket. Set after the call log message is created in the database.
	 */
	messageId: string;
	/**
	 * Call Log Id.
	 */
	callId: string;
	callerData: {
		userId: string;
		firstName: string;
		lastName: string;
		avatar: string | null;
	};
	callerSocketId: string; // Socket ID of the caller
	receiverId: string;
	receiverSocketId: string | null = null; // Socket ID of the receiver

	// Ref timeout for unanswered calls, will be set when the call is initiated and cleared when the call is accepted or rejected
	unansweredCallTimeout: NodeJS.Timeout | null = null;
	constructor(options: CallManagerOptions) {
		this.messageId = options.messageId;
		this.callId = options.callId;
		this.callerData = options.callerData;
		this.callerSocketId = options.callerSocketId;
		this.receiverId = options.receiverId;

		// Add global userInCall for both
		global.usersInCall.set(this.callerId, this.callId);
		global.usersInCall.set(this.receiverId, this.callId);

		// Join the caller to a personal room for this call session, so we can easily emit events to them
		this.callerSocket?.join(this.callId);

		this.#initialize();
	}

	get callerId() {
		return this.callerData.userId;
	}

	/**
	 * Returns the socket of the caller
	 */
	get callerSocket() {
		return global.io.sockets.sockets.get(this.callerSocketId) ?? null;
	}

	/**
	 * Returns the socket of the receiver, if connected
	 */
	get receiverSocket() {
		if (!this.receiverSocketId) return null;

		return global.io.sockets.sockets.get(this.receiverSocketId) ?? null;
	}

	#initialize() {
		// After initialized, make a cooldown like for 2 minutes for ringing
		this.unansweredCallTimeout = setTimeout(
			() => {
				// Broadcast to both parties in case the caller is still
				// waiting or the receiver just missed the notification
				const payload = {
					messageId: this.messageId,
					callLogId: this.callId,
					reason: 'missed' as const,
				};
				dispatchCallRejected(this.callerId, payload);
				dispatchCallRejected(this.receiverId, payload);

				this.dispose();
			},
			2 * 60 * 1000
		); // 2 minutes
	}

	receiverJoin(socketId: string) {
		this.receiverSocketId = socketId;
		this.receiverSocket?.join(this.callId);

		// Clear the unanswered call timeout since the receiver has joined
		this.#clearTimeout();
	}

	#clearTimeout() {
		if (this.unansweredCallTimeout) {
			clearTimeout(this.unansweredCallTimeout);
			this.unansweredCallTimeout = null;
		}
	}

	dispose() {
		this.#clearTimeout();

		// Clean up global state
		global.activeCallSessions.delete(this.callId);
		global.usersInCall.delete(this.callerId);
		global.usersInCall.delete(this.receiverId);

		this.callerSocket?.leave(this.callId);
		this.receiverSocket?.leave(this.callId);
	}
}

export default CallManager;
