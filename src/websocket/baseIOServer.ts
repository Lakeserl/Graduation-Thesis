import { Server } from 'socket.io';

class BaseIOServer {
	protected io: Server;

	constructor(io: Server) {
		this.io = io;
	}
}

export default BaseIOServer;
