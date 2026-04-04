import CallManager from '@/websocket/manager/CallManager';
import type Peer from 'simple-peer';
import { Server as SocketIOServer } from 'socket.io';

declare global {
	var io: SocketIOServer;
	/** callLogId → CallManager */
	var activeCallSessions: Map<string, CallManager>;
	/** `${callerId}:${receiverId}` → expiry timestamp (Aka cooldown penalty) */
	var callCooldowns: Map<string, number>;
	/** userId → callLogId (user is in call or ringing) */
	var usersInCall: Map<string, string>;
}

export interface BEResponse<T> {
	message: string;
	code: number;
	success: boolean;
	data: T;
}

export interface PeerData {
	peerConnection: Peer.Instance;
	stream: MediaStream | undefined;
}
