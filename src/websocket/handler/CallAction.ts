import { CallActionPayload } from '@/websocket/protocol';
import { Server, Socket } from 'socket.io';
import baseSocket from '../baseSocket';

export class CallActionSocket extends baseSocket {
	constructor(io: Server, socket: Socket) {
		super(io, socket);
	}

	handle(payload: Omit<CallActionPayload, 'op'>) {
		switch (payload.t) {
			case 'CALL_END':
				break;
			case 'CALL_RECEIVE_OFFER':
				break;
			case 'CALL_RECEIVE_ANSWER':
				break;
			case 'CALL_RECEIVE_ICE_CANDIDATE':
				break;
			default:
				console.warn('Unknown CALL_ACTION for type', payload.t);
		}
	}
}
