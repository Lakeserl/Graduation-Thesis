import { Server as SocketIOServer } from 'socket.io';

declare global {
	var io: SocketIOServer;
	/** callLogId → { callerId, receiverId, callerInfo } */
	var activeCallSessions: Map<
		string,
		{
			callerId: string;
			receiverId: string;
			callerInfo: {
				userId: string;
				firstName: string;
				lastName: string;
				avatar: string | null;
			};
		}
	>;
	/** `${callerId}:${receiverId}` → expiry timestamp */
	var callCooldowns: Map<string, number>;
	/** userId → callLogId (user is in call or ringing) */
	var usersInCall: Map<string, string>;
	/** callLogId → timeout handle (auto-miss timers) */
	var callRingingTimers: Map<string, ReturnType<typeof setTimeout>>;
}
