import { Server, Socket } from 'socket.io';
import BaseIOServer from './baseIOServer';

class baseSocket extends BaseIOServer {
	socket: Socket;
	constructor(io: Server, socket: Socket) {
		super(io);
		this.socket = socket;
	}

	get userId() {
		return this.socket.data.userId as string;
	}
}

export default baseSocket;
